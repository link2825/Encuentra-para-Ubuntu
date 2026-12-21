"""Synthetic coverage for intelligent parsing, index migration and local providers."""
from contextlib import closing
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging/usr/lib/encuentra'))
import engine
import search_metadata
from smart_search import QueryError, VOCAB, parse


NOW = dt.datetime(2026, 12, 8, 12)


class SmartSearchTests(unittest.TestCase):
    def setUp(self):
        staging = TemporaryDirectory()
        self.addCleanup(staging.cleanup)
        self.data = Path(staging.name)
        local = self.data / 'local'
        local.mkdir()
        self.root = str(local)
        self.nas = 'smb://synthetic.invalid/share'
        self.config = {'hide_technical': False, 'roots': [{'path': self.root}, {'path': self.nas}],
                       'search_locations': {'download': str(local / 'Descargas')}}
        for attribute, value in (('DATA', self.data), ('CONFIG', self.data/'config.json')):
            patcher = patch.object(engine, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def row(self, name, day='2026-12-07', *, size=None, folder=False, empty=None, root=None):
        base = root or self.root
        path = base + '/' + name
        filename = name.rsplit('/', 1)[-1]
        ext = '/folder' if folder else Path(name).suffix.lower().lstrip('.')
        modified = dt.datetime.fromisoformat(day).timestamp() if day else 0
        with engine.database() as conn:
            conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                         (base, path, filename, engine.normalize(filename), ext, modified))
            if empty is not None or size is not None:
                conn.execute(search_metadata.WRITE_META,
                             (base, path, size, None, None, None, None, None, None, empty))
        return path

    def query(self, text, *, notices=None, offset=0, limit=100):
        with engine.database() as conn:
            return [
                row[1] for row in engine.search(conn, self.config, parse(text, NOW), offset=offset,
                                                limit=limit, notices=notices)
            ]

    def test_required_index_queries(self):
        for name, day in [('Q1.docx', '2026-01-01'), ('Q2.docm', '2026-01-31'),
                          ('February.doc', '2026-02-01'), ('wrong year.xlsx', '2026-11-01'),
                          ('Libro.xlsb', '2025-11-30'), ('ayer.JPG', '2026-12-07'),
                          ('hoy.png', '2026-12-08'), ('invoice.pdf', '2026-11-01'),
                          ('CFDI.pdf', '2026-11-15'), ('Factura corriente.pdf', '2026-12-08'),
                          ('final.docx', '2026-03-31'), ('April.txt', '2026-04-01')]:
            self.row(name, day)
        self.row('clip.mp4', size=2000000001)
        self.row('border.mp4', size=2000000000)
        self.row('remoto.odt', root=self.nas)
        self.row('Descargas/fichero.bin', size=100000001)
        self.row('Descargas-otra/fichero2.bin', size=100000001)
        self.row('carpeta', folder=True, empty=True)
        self.row('ocupada', folder=True, empty=False)
        self.row('duplicados/igual.txt')
        self.row('alterno/igual.txt')
        cases = {
            'documentos word enero': ['Q1.docx', 'Q2.docm'],
            'excel noviembre 2025': ['Libro.xlsb'],
            'fotos de ayer': ['ayer.JPG'],
            'videos mayores de 2 gb': ['clip.mp4'],
            'facturas pdf del mes pasado': ['invoice.pdf'],
            'documentos recientes en el nas': ['remoto.odt'],
            'archivos grandes en descargas': ['fichero.bin'],
            'fotos excepto png': ['ayer.JPG'],
            'últimos 20 documentos word': ['final.docx', 'February.doc', 'Q2.docm', 'Q1.docx'],
            'archivos modificados entre enero y marzo': ['February.doc', 'final.docx', 'Q1.docx', 'Q2.docm'],
            'carpetas vacías': ['carpeta'],
            'pdf que empiecen con factura': ['Factura corriente.pdf'],
            'archivos con nombres duplicados': ['igual.txt', 'igual.txt'],
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(self.query(query), expected)
        self.assertEqual(parse('documentos word enero', NOW).summary, 'Word · Enero 2026 · Todas las ubicaciones')

    def test_extension_prefix_matches_full_query_on_hits_and_fallback(self):
        import search_index

        excluded = self.root + '/excluido'
        self.config['excludes'] = [excluded]
        with engine.database() as conn:
            data = []
            for index in range(1, 4501):
                ext = 'pdf' if index < 45 or index > 4200 else 'txt'
                name = f'{index:05}.{ext}'
                path = f'{self.root}/{'excluido/' if index < 5 else ''}{name}'
                data.append((self.root, path, name, name, ext, index))
                if index in {20, 22}:
                    data.append((self.nas, path, name, name, ext, index + 1))
            conn.executemany('INSERT INTO files VALUES (?,?,?,?,?,?)', data)
            for query, limit, offset in [
                ('pdf', 10, 0), ('pdf', 45, 10), ('ext:pdf', 15, 30),
                ('ext:pdf;txt', 20, 30), ('ext:pdf', 40, 240),
            ]:
                with self.subTest(query=query, limit=limit, offset=offset):
                    plan = parse(query, NOW)
                    actual = engine.search(conn, self.config, plan, limit=limit, offset=offset)
                    with patch.object(search_index, 'MAX_PREFIX_PAGE_END', 0):
                        expected = engine.search(conn, self.config, plan, limit=limit, offset=offset)
                    self.assertEqual(actual, expected)

    def test_reference_examples_and_results(self):
        source = Path(engine.__file__).with_name('everything_catalog.json')
        catalog = json.loads(source.read_text())
        entries = catalog['entries']
        self.assertEqual(catalog['version'], 1)
        self.assertEqual(len({(item['id'], item['kind']) for item in entries}), len(entries))
        self.assertEqual(len(entries), 813)
        samples = {
            'dm:enero': ['Word.docx'],
            'ext:docx;pdf': ['café.pdf', 'cafeína.pdf', 'factura.pdf', 'Word.docx'],
            'name:factura': ['factura.pdf'],
            'parent:/lab': ['café.pdf'],
            'parent-path:/lab': ['café.pdf'],
            'case:Word': ['Word.docx'],
            'diacritics:café': ['café.pdf'],
            'no-diacritics:café': ['café.pdf', 'cafeína.pdf'],
            'file:': ['audio.mp3', 'café.pdf', 'cafeína.pdf', 'factura.pdf', 'foto.jpg',
                      'video.mp4', 'Word.docx', 'zip.zip'],
            'folder:': ['Carpeta', 'Informe'],
            'stem:informe': ['Informe'],
            'path:/documentos': ['factura.pdf'],
            'wildcards:*.pdf': ['café.pdf', 'cafeína.pdf', 'factura.pdf'],
            'audio:': ['audio.mp3'],
            'doc:': ['café.pdf', 'cafeína.pdf', 'factura.pdf', 'Word.docx'],
            'image:': ['foto.jpg'],
            'video:': ['video.mp4'],
            'zip:': ['zip.zip'],
            'pdf y factura': ['factura.pdf'],
            'fotos excepto png': ['foto.jpg'],
            '"documentos word enero"': [],
        }
        for name in ('audio.mp3', 'cafeína.pdf', 'foto.jpg', 'video.mp4', 'zip.zip'):
            self.row(name)
        self.row('café.pdf', root='/lab')
        self.row('factura.pdf', root='/documentos')
        self.row('Word.docx', day='2026-01-31')
        self.row('Carpeta', folder=True, empty=True)
        self.row('Informe', folder=True)
        with engine.database() as conn:
            for entry in entries:
                if entry['status'] != 'compatible':
                    continue
                key, query = entry['id'], entry['examples'][0]
                with self.subTest(kind=entry['kind'], name=key):
                    parsed = parse(query, NOW)
                    if entry['kind'] == 'date-constant':
                        atom = parsed.tree.items[0]
                        self.assertEqual(atom.field, 'modified')
                        if key == 'unknown':
                            self.assertEqual(atom.operation, 'unknown')
                        else:
                            self.assertLess(atom.value[0], atom.value[1])
                    elif entry['kind'] == 'unit':
                        from smart_search import SIZES
                        self.assertEqual(parsed.tree.items[0].value, 2 * SIZES[key])
                    else:
                        result = engine.search(conn, self.config, parsed)
                        self.assertEqual([row[1] for row in result], samples[query])

    def test_every_category_alias_and_extension(self):
        for key, group in VOCAB['categories'].items():
            for alias in group['aliases']:
                with self.subTest(category=key, alias=alias):
                    self.assertEqual(parse(alias, NOW).tree.items[0].field, 'category')
                    self.assertEqual(parse(alias, NOW).tree.items[0].value, key)
            for extension in group['extensions']:
                with self.subTest(category=key, extension=extension):
                    self.assertEqual(parse('ext:' + extension, NOW).tree.items[0].value, (extension,))

    def test_every_professional_alias(self):
        for term, group in VOCAB['professional'].items():
            for alias in group['aliases']:
                with self.subTest(term=term, alias=alias):
                    self.assertEqual(parse(alias.upper() if term == 'sat' else alias, NOW).tree.items[0].operation, 'synonyms')
                    self.assertIn(term, parse(alias.upper() if term == 'sat' else alias, NOW).tree.items[0].value)

    def test_every_location_alias(self):
        for location, group in VOCAB['locations'].items():
            for alias in group['aliases']:
                with self.subTest(location=location, alias=alias):
                    self.assertEqual(parse('en ' + alias, NOW).tree.items[0].value, location)

    def test_unicode_boolean_quotes_and_ambiguity(self):
        self.row('Cotización Azul.docx')
        self.row('Cotizacion Azul.pdf')
        self.row('Azul|Rojo.txt')
        self.row('documentos word enero.txt')
        self.row('한글.txt')
        self.assertEqual(self.query('cotizacion y (pdf o word) excepto docx'), ['Cotizacion Azul.pdf'])
        self.assertEqual(self.query('"Azul|Rojo.txt"'), ['Azul|Rojo.txt'])
        self.assertEqual(self.query('"documentos word enero"'), ['documentos word enero.txt'])
        self.assertEqual(self.query('whole-word:azul ext:pdf;docx'), ['Cotización Azul.docx', 'Cotizacion Azul.pdf'])
        self.assertEqual(self.query('case:nombre:"Cotización Azul"'), ['Cotización Azul.docx'])
        self.assertEqual(self.query('diacritics:cotización'), ['Cotización Azul.docx'])
        self.assertEqual(self.query('*.txt'), ['Azul|Rojo.txt', 'documentos word enero.txt', '한글.txt'])
        self.assertEqual(self.query('한글'), ['한글.txt'])
        self.assertEqual(self.query("\"x'; DROP TABLE files; --\""), [])
        self.assertEqual(self.query('pdf'), ['Cotizacion Azul.pdf'])
        for malformed in ('pdf o', '(pdf', 'pdf word', 'enero febrero', 'tamaño:1zz', 'páginas:sin-cantidad', 'solo la'):
            with self.subTest(malformed=malformed), self.assertRaises(QueryError):
                self.query(malformed)

    def test_period_dates_and_quantity(self):
        self.row('equinoccio.txt', '2026-03-29T01:59:59', size=1048576)
        self.row('fin.txt', '2026-03-31T23:59:59', size=1000000)
        self.row('inicio.txt', '2026-04-01T00:00:00', size=999999)
        self.row('sin-fecha.txt', '', size=None)
        self.assertEqual(self.query('dm:marzo'), ['equinoccio.txt', 'fin.txt'])
        self.assertEqual(self.query('dm:!=marzo'), ['inicio.txt'])
        self.assertEqual(self.query('size:>=1MiB'), ['equinoccio.txt'])
        self.assertEqual(self.query('entre 1 MB y 1 MiB'), ['equinoccio.txt', 'fin.txt'])
        self.assertEqual(self.query('size:unknown'), ['sin-fecha.txt'])
        self.assertEqual(self.query('hasta marzo'), ['equinoccio.txt', 'fin.txt'])
        for term in ('antier', 'mañana', 'próxima semana', 'mes pasado', 'próximo año',
                     'hace 3 días', 'últimas 4 horas', '2 trimestre 2026', '2 semestre 2026',
                     '1 de diciembre de 2026', 'nov 2025', 'enero de 2025', 'viernes', '2026-11-30'):
            with self.subTest(term=term):
                self.assertEqual(parse(term, NOW).tree.items[0].field, 'modified')

    def test_pagination_and_empty_legacy_index(self):
        with closing(sqlite3.connect(self.data / 'files.db')) as conn, conn:
            conn.execute('CREATE TABLE files(root TEXT,path TEXT,name TEXT,norm TEXT,ext TEXT,modified REAL)')
            conn.execute('INSERT INTO files VALUES(?,?,?,?,?,?)', (self.root, self.root+'/a.docx', 'a.docx', 'a.docx', 'docx', 1))
        self.row('b.docx')
        self.row('c.docx')
        self.assertEqual(self.query('primeros 2 word', limit=1), ['a.docx'])
        self.assertEqual(self.query('primeros 2 word', limit=1, offset=1), ['b.docx'])
        self.assertEqual(self.query('primeros 2 word', offset=2), [])
        self.assertEqual(self.query('size:unknown'), ['a.docx', 'b.docx', 'c.docx'])

    def test_deferred_content_keeps_remote_and_symlink_unread(self):
        local = Path(self.row('plan.txt'))
        local.write_text('PresupUésto sintético')
        self.row('plan remoto.txt', root=self.nas)
        link = Path(self.row('link.txt'))
        link.symlink_to(local)
        notices = []
        self.assertEqual(self.query('documentos que contienen presupuesto', notices=notices), ['plan.txt'])
        self.assertTrue(any('no local' in line for line in notices))
        self.assertEqual(self.query('documentos que contienen aviones'), [])

    def test_deferred_media_predicates(self):
        self.row('synthetic.flac')
        self.row('video.mp4')
        def sample(root, path, extension, fields, mounts):
            return {'artist': 'Queen'} if extension == 'flac' else {'width': 3840, 'duration': 601}
        with patch.object(search_metadata, 'extract', side_effect=sample):
            self.assertEqual(self.query('música de Queen en flac'), ['synthetic.flac'])
            self.assertEqual(self.query('videos 4k de más de 10 minutos'), ['video.mp4'])
            self.assertEqual(self.query('videos 4k de más de 11 minutos'), [])

    def test_office_zip_and_eml_metadata_with_synthetic_files(self):
        import zipfile
        office = self.row('informe.docx')
        with zipfile.ZipFile(office, 'w') as archive:
            archive.writestr('docProps/core.xml', '<core><creator>Autora de prueba</creator></core>')
            archive.writestr('docProps/app.xml', '<props><Pages>7</Pages></props>')
            archive.writestr('word/document.xml', '<document><p>Presupuesto sintético</p></document>')
        self.assertEqual(self.query('docx autor:Autora páginas:>=7'), ['informe.docx'])
        self.assertEqual(self.query('documentos que contienen presupuesto'), ['informe.docx'])
        self.assertEqual(self.query('ext:docx archive-count:3'), ['informe.docx'])
        message = Path(self.row('mensaje.eml'))
        message.write_text('From: fixture@example.invalid\nTo: recipient@example.invalid\n'
                           'Subject: Presupuesto\n\nTexto sintético.\n')
        self.assertEqual(self.query('correo remitente:fixture@example.invalid asunto:presupuesto'), ['mensaje.eml'])
        self.assertEqual(self.query('correo destinatario:recipient'), ['mensaje.eml'])

    def test_deferred_cancellation_does_not_open_candidates(self):
        self.row('documento.txt')
        with engine.database() as conn, patch.object(search_metadata, 'extract') as load:
            observed = engine.search(conn, self.config, parse('content:muestra', NOW),
                                     cancelled=lambda: True)
        self.assertEqual(observed, [])
        load.assert_not_called()

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requiere ffmpeg y ffprobe')
    def test_actual_flac_metadata(self):
        media = self.row('sample.flac')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=8000:cl=mono',
                        '-t', '0.1', '-metadata', 'artist=Queen', media], check=True, timeout=10)
        self.assertEqual(self.query('música de Queen en flac'), ['sample.flac'])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Requiere ffmpeg y ffprobe')
    def test_synthetic_4k_metadata(self):
        media = self.row('muestra-4k.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=black:s=3840x2160:r=1/601',
                        '-frames:v', '1', '-threads', '1', '-c:v', 'mpeg4', '-movflags', '+faststart',
                        media], check=True, timeout=10)
        self.assertEqual(self.query('videos 4k de más de 10 minutos'), ['muestra-4k.mp4'])

    @unittest.skipUnless(importlib.util.find_spec('PIL'), 'Requiere Pillow')
    def test_synthetic_photo_exif(self):
        from PIL import Image
        photo = self.row('muestra.jpg')
        exif = Image.Exif()
        exif[271] = 'FixtureCam'
        exif[272] = 'ModelX'
        exif[274] = 1
        image = Image.new('RGB', (96, 48))
        image.save(photo, exif=exif)
        self.assertEqual(self.query('fotos fabricante:FixtureCam width:96 orientation:1'), ['muestra.jpg'])
        self.assertEqual(self.query('fotos modelo-camara:ModelY'), [])

    @unittest.skipUnless(importlib.util.find_spec('regex'), 'Requiere python3-regex')
    def test_regex(self):
        self.row('Alpha0001.txt')
        self.row('other.txt')
        self.assertEqual(self.query(r'regex:"^alpha\d+\.txt$"'), ['Alpha0001.txt'])
        with self.assertRaises(QueryError):
            self.query('regex:"["')

    def test_index_refresh_populates_attributes_and_keeps_old_search(self):
        directory = Path(self.root) / 'empty'
        directory.mkdir()
        (Path(self.root) / 'empty.txt').touch()
        engine.save(self.config | {'roots': [{'path': self.root}], 'minutes': 0})
        self.assertTrue(engine.scan(force=True))
        self.assertEqual(self.query('carpetas vacías'), ['empty'])
        self.assertEqual(self.query('size:=0'), ['empty.txt'])
        with engine.database() as conn:
            self.assertEqual([row[1] for row in engine.search(conn, self.config, engine.local_filters('empty'))],
                             ['empty', 'empty.txt'])
        (Path(self.root) / 'empty.txt').unlink()
        self.assertTrue(engine.scan(force=True))
        with engine.database() as conn:
            self.assertIsNone(conn.execute('SELECT size FROM file_meta WHERE path LIKE ?', ('%.txt',)).fetchone())


if __name__ == '__main__':
    unittest.main()
