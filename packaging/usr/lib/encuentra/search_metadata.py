"""Index attributes and read explicitly requested metadata from bounded local input."""

from collections import OrderedDict
from contextlib import contextmanager
from email import policy
from email.parser import BytesHeaderParser
from fractions import Fraction
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from threading import Lock
from xml.etree import ElementTree
import zipfile

from smart_search import DEFERRED_NUMERIC, matches


MAX_CANDIDATES = 100
MAX_BYTES = 2 * 1024**2
MEDIA_FORMATS = {
    'flac': 'flac', 'mp3': 'mp3', 'ogg': 'ogg', 'opus': 'ogg',
    'mp4': 'mov', 'm4v': 'mov', 'm4a': 'mov', 'mov': 'mov',
    'mkv': 'matroska', 'webm': 'matroska', 'avi': 'avi', 'wav': 'wav',
}
MEDIA_FIELDS = {'duration', 'width', 'height', 'artist', 'album', 'genre', 'composer', 'title',
                'channels', 'bitrate', 'sample_rate', 'fps', 'codec'}
IMAGE_FIELDS = {'width', 'height', 'camera_make', 'camera_model', 'date_taken', 'iso_speed',
                'orientation', 'focal_length', 'aperture', 'exposure'}
IMAGE_FORMATS = {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG', 'tiff': 'TIFF', 'tif': 'TIFF',
                 'webp': 'WEBP', 'gif': 'GIF', 'avif': 'AVIF'}
DOC_FIELDS = {'content', 'title', 'subject', 'author', 'company', 'comment', 'pages', 'words'}
MAIL_FIELDS = {'title', 'subject', 'sender', 'recipient'}
ARCHIVE_FIELDS = {'archive_count', 'uncompressed', 'archive_names'}
OFFICE_FORMATS = {'docx', 'docm', 'dotx', 'dotm', 'xlsx', 'xlsm', 'pptx', 'pptm',
                  'odt', 'ods', 'odp', 'ott', 'epub'}
_cache = OrderedDict()
_cache_lock = Lock()
TEXT_FORMATS = {'txt', 'md', 'csv', 'log', 'ini', 'conf', 'rst', 'rtf', 'py', 'json', 'xml', 'yaml', 'yml'}
SUPPORTED_METADATA = {
    **{ext: {'content'} for ext in TEXT_FORMATS},
    **{ext: MEDIA_FIELDS for ext in MEDIA_FORMATS},
    **{ext: IMAGE_FIELDS for ext in IMAGE_FORMATS},
    **{ext: DOC_FIELDS | ARCHIVE_FIELDS for ext in OFFICE_FORMATS},
    'zip': ARCHIVE_FIELDS, 'eml': MAIL_FIELDS,
}
REMOTE_FILESYSTEMS = {'cifs', 'smb3', 'nfs', 'nfs4', '9p', 'ceph', 'glusterfs', 'davfs', 'virtiofs', 'fuseblk'}
UNVERIFIED_LOCAL = {'autofs'}
WRITE_META = '''INSERT OR REPLACE INTO file_meta
    (root,path,size,allocated,created,accessed,owner,mode,symlink,empty)
    VALUES(?,?,?,?,?,?,?,?,?,?)'''

METADATA_FIELDS = ('size', 'allocated', 'created', 'accessed', 'owner', 'mode', 'symlink', 'empty')
# Do not replace known values with missing attributes from another provider.
MERGE_META = """INSERT INTO file_meta (root,path,size,allocated,created,accessed,owner,mode,symlink,empty)
    SELECT root,path,?,?,?,?,?,?,?,? FROM files WHERE root=? AND path=? """
MERGE_FIELDS = ' ON CONFLICT(root,path) DO UPDATE SET ' + ','.join(
    f'{field}=coalesce(excluded.{field},file_meta.{field})' for field in METADATA_FIELDS
)
FILL_FIELDS = (
    ' ON CONFLICT(root,path) DO UPDATE SET ' + ','.join(
        f'{field}=coalesce(file_meta.{field},excluded.{field})' for field in METADATA_FIELDS
    )
)
GIO_ATTRIBUTES = ('standard::size,standard::allocated-size,standard::is-symlink,'
                  'time::created,time::access,time::modified,owner::user,unix::mode')
LOCAL_FILESYSTEMS = {
    'ext2', 'ext3', 'ext4', 'btrfs', 'xfs', 'f2fs', 'zfs', 'bcachefs', 'jfs', 'reiserfs',
    'tmpfs', 'overlay', 'ntfs-fuse', 'ntfs3', 'vfat', 'exfat', 'hfs', 'hfsplus', 'udf', 'iso9660',
}


INDEX_SCHEMA = '''
        CREATE TABLE IF NOT EXISTS file_meta(
            root TEXT NOT NULL, path TEXT NOT NULL, size INTEGER, allocated INTEGER,
            created REAL, accessed REAL, owner TEXT, mode INTEGER, symlink INTEGER, empty INTEGER,
            PRIMARY KEY(root,path)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS file_meta_migration(
            id INTEGER PRIMARY KEY CHECK(id=1), last_row INTEGER NOT NULL, complete INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS files_ext_modified ON files(ext,modified);
        CREATE INDEX IF NOT EXISTS files_norm ON files(norm);
        CREATE INDEX IF NOT EXISTS files_smart_name
            ON files((ext='/folder') DESC,norm,path,root);
'''


def indexable(path):
    """SQLite stores UTF-8 text, while a file name can hold any bytes."""
    try:
        path.encode()
    except UnicodeEncodeError:
        return False
    return True


def local_attributes(path, directory, allow_directory_read):
    details = os.lstat(path)
    link = stat.S_ISLNK(details.st_mode)
    empty = None
    if directory and not link and allow_directory_read:
        try:
            with os.scandir(path) as children:
                empty = next(children, None) is None
        except OSError:
            pass
    return stat_attributes(details, directory, empty)


def stat_attributes(details, directory, empty=None):
    return (
        None if directory else details.st_size,
        None if directory else details.st_blocks * 512,
        getattr(details, 'st_birthtime', None), details.st_atime, str(details.st_uid),
        stat.S_IMODE(details.st_mode), stat.S_ISLNK(details.st_mode), empty,
    )


def gio_attributes(info, directory):
    def optional(attribute, getter):
        return getter(attribute) if info.has_attribute(attribute) else None

    return (
        None if directory else optional('standard::size', info.get_attribute_uint64),
        None if directory else optional('standard::allocated-size', info.get_attribute_uint64),
        optional('time::created', info.get_attribute_uint64) or None,
        optional('time::access', info.get_attribute_uint64) or None,
        optional('owner::user', info.get_attribute_string),
        optional('unix::mode', lambda key: stat.S_IMODE(info.get_attribute_uint32(key))),
        optional('standard::is-symlink', info.get_attribute_boolean), None,
    )


def unescape_mount(value):
    return re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), value)


def ntfs_block_device(source):
    """Recognize NTFS on a disk or partition using the mounted block device."""
    try:
        device = Path(source).resolve(strict=True)
        if not device.is_relative_to('/dev') or not stat.S_ISBLK(device.stat().st_mode):
            return False
        details = subprocess.run(
            ['/usr/bin/lsblk', '--json', '--nodeps', '--output', 'TYPE,FSTYPE', '--', str(device)],
            check=True, capture_output=True, text=True, timeout=.5)
        entries = json.loads(details.stdout)['blockdevices']
        return len(entries) == 1 and entries[0]['type'] in {'disk', 'part'} and entries[0]['fstype'] == 'ntfs'
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def mount_points():
    """Resolve FUSE block mounts using mountinfo and local block metadata only."""
    if os.name == 'nt':
        return {}
    with open('/proc/self/mountinfo', encoding='utf-8', errors='surrogateescape') as source:
        return parse_mounts(source, ntfs_block_device)


def parse_mounts(lines, is_ntfs):
    mounts, checked = {}, {}
    for line in lines:
        left, right = line.split(' - ', 1)
        filesystem, source, _ = right.split(maxsplit=2)
        if filesystem == 'fuseblk':
            source = unescape_mount(source)
            if source not in checked:
                checked[source] = is_ntfs(source)
            if checked[source]:
                filesystem = 'ntfs-fuse'
        mounts[Path(unescape_mount(left.split()[4]))] = filesystem
    return mounts


def nonlocal_mount(path, mounts):
    for parent in (path, *path.parents):
        if parent in mounts:
            filesystem = mounts[parent]
            return filesystem in REMOTE_FILESYSTEMS | UNVERIFIED_LOCAL or filesystem.startswith('fuse')
    return True


class LocalIndexStat:
    """Read attributes without traversing links, automounts or non-local mounts."""

    def __init__(self, mounts):
        self.mounts = mounts
        self.known_parents = {}
        self.parent = None
        self.fd = None

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.parent = None

    def attributes(self, root, path, directory):
        if not root or not path or not root.startswith('/') or not path.startswith('/'):
            return None
        base, target = Path(root), Path(path)
        if '..' in target.parts or not target.is_relative_to(base) or target == Path('/'):
            return None
        parent = target.parent
        if parent not in self.known_parents:
            # A mounted ancestor may be local only if the entire path to it is local.
            types = [self.mounts[p] for p in (parent, *parent.parents) if p in self.mounts]
            if len(self.known_parents) >= 512:
                self.known_parents.clear()
            self.known_parents[parent] = bool(types) and all(t in LOCAL_FILESYSTEMS for t in types)
        if not self.known_parents[parent] or (
                target in self.mounts and self.mounts[target] not in LOCAL_FILESYSTEMS):
            return None
        flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            if self.parent != parent:
                self.close()
                self.fd = os.open('/', flags)
                for component in parent.parts[1:]:
                    fd = os.open(component, flags, dir_fd=self.fd)
                    os.close(self.fd)
                    self.fd = fd
                self.parent = parent
            details = os.stat(target.name, dir_fd=self.fd, follow_symlinks=False)
            if directory != stat.S_ISDIR(details.st_mode):
                return None
            if directory:
                # An older index can omit hidden children. Absence in SQLite
                # therefore cannot prove that a folder is empty.
                fd = os.open(target.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=self.fd)
                try:
                    with os.scandir(fd) as children:
                        empty = next(children, None) is None
                finally:
                    os.close(fd)
                return stat_attributes(details, True, empty)
            if stat.S_ISREG(details.st_mode):
                return stat_attributes(details, False)
        except OSError:
            self.close()
        return None


@contextmanager
def open_indexed(root, path, mounts):
    """Open by descriptor, refusing symlinks, remote mounts and special files."""
    if os.name == 'nt':
        from windows_paths import read_local_file

        with read_local_file(root, path) as stream:
            yield stream
        return
    base, target = Path(root), Path(path)
    if not base.is_absolute() or not target.is_absolute() or not target.is_relative_to(base):
        raise OSError('Ruta fuera del índice local')
    if '..' in target.parts or nonlocal_mount(target, mounts):
        raise OSError('Origen no local')
    if any(nonlocal_mount(part, mounts) for part in target.parents if part in mounts):
        raise OSError('Origen montado no local')
    directory = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open('/', directory)
    try:
        for part in target.parts[1:-1]:
            child = os.open(part, directory, dir_fd=fd)
            os.close(fd)
            fd = child
        parent_device = os.fstat(fd).st_dev
        file_fd = os.open(target.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        with os.fdopen(file_fd, 'rb') as stream:
            details = os.fstat(stream.fileno())
            if not stat.S_ISREG(details.st_mode) or parent_device != details.st_dev:
                raise OSError('No es un archivo regular en el directorio indexado')
            yield stream
    finally:
        os.close(fd)


def numeric(result, location, fields):
    for key, output in fields.items():
        value = location.get(key)
        if output not in result and value not in (None, 'N/A'):
            try:
                result[output] = float(Fraction(str(value)))
            except (ValueError, ZeroDivisionError, OverflowError):
                pass


def probe_media(data, extension):
    command = shutil.which('ffprobe')
    if not command:
        return {}
    result = subprocess.run(
        [command, '-v', 'error', '-protocol_whitelist', 'pipe', '-f', MEDIA_FORMATS[extension],
         '-show_entries', 'stream=width,height,duration,codec_name,channels,bit_rate,sample_rate,avg_frame_rate:'
                          'stream_tags=artist,album,genre,composer,title:format=duration,bit_rate:'
                          'format_tags=artist,album,genre,composer,title',
         '-of', 'json', '-i', 'pipe:0'],
        input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=1, check=False,
    )
    if result.returncode or len(result.stdout) > 65536:
        return {}
    raw = json.loads(result.stdout)
    metadata = {}
    for item in [raw.get('format', {}), *raw.get('streams', [])]:
        for key, value in item.get('tags', {}).items():
            field = key.casefold()
            if field in MEDIA_FIELDS:
                metadata.setdefault(field, value)
        numeric(metadata, item, {
            'duration': 'duration', 'width': 'width', 'height': 'height', 'bit_rate': 'bitrate',
            'channels': 'channels', 'sample_rate': 'sample_rate', 'avg_frame_rate': 'fps',
        })
        if item.get('codec_name'):
            metadata.setdefault('codec', item['codec_name'])
    return metadata


def probe_image(data, extension):
    try:
        from PIL import ExifTags, Image
    except ImportError:
        return {}
    fields = {'Make': 'camera_make', 'Model': 'camera_model', 'Orientation': 'orientation',
              'DateTimeOriginal': 'date_taken', 'ISOSpeedRatings': 'iso_speed', 'PhotographicSensitivity': 'iso_speed',
              'FocalLength': 'focal_length', 'FNumber': 'aperture', 'ExposureTime': 'exposure'}
    try:
        with Image.open(BytesIO(data), formats=[IMAGE_FORMATS[extension]]) as image:
            metadata = {'width': image.width, 'height': image.height}
            exif = image.getexif()
            entries = dict(exif) | exif.get_ifd(ExifTags.IFD.Exif)
            for identifier, value in entries.items():
                field = fields.get(ExifTags.TAGS.get(identifier))
                if field in DEFERRED_NUMERIC:
                    metadata[field] = float(value)
                elif field and isinstance(value, str):
                    metadata[field] = value[:512]
            return metadata
    except (KeyError, OSError, TypeError, ValueError, Image.DecompressionBombError):
        return {}


def read_xml(archive, name):
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_BYTES:
        return None
    with archive.open(info) as member:
        xml = member.read(MAX_BYTES + 1)
    if len(xml) > MAX_BYTES or b'<!DOCTYPE' in xml.upper() or b'\x00' in xml:
        return None
    return ElementTree.fromstring(xml)


def zip_metadata(data, fields, extension):
    result = {}
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 4096:
            return {}
        if fields & ARCHIVE_FIELDS:
            files = [info for info in members if not info.is_dir()]
            result.update(archive_count=len(files), uncompressed=sum(item.file_size for item in files))
            if 'archive_names' in fields:
                result['archive_names'] = '\n'.join(item.filename for item in files)[:MAX_BYTES]
        if not (fields & DOC_FIELDS):
            return result
        styled_fields = {
            'title': 'title', 'subject': 'subject', 'creator': 'author', 'initial-creator': 'author',
            'description': 'comment', 'company': 'company', 'pages': 'pages', 'words': 'words',
        }
        for name in ('docProps/core.xml', 'docProps/app.xml', 'meta.xml'):
            xml = read_xml(archive, name)
            if xml is None:
                continue
            for element in xml.iter():
                field = styled_fields.get(element.tag.rsplit('}', 1)[-1].casefold())
                if field in fields and element.text:
                    if field in DEFERRED_NUMERIC:
                        if element.text.isdecimal() and len(element.text) <= 15:
                            result[field] = int(element.text)
                    else:
                        result[field] = element.text
                for attribute, value in element.attrib.items():
                    local = attribute.rsplit('}', 1)[-1]
                    if field := {'page-count':'pages', 'word-count':'words'}.get(local):
                        if field in fields and value.isdecimal() and len(value) <= 15:
                            result[field] = int(value)
        if 'content' in fields:
            roots = {
                'docx': ['word/document.xml'], 'docm': ['word/document.xml'],
                'dotx': ['word/document.xml'], 'dotm': ['word/document.xml'],
                'odt': ['content.xml'], 'ods': ['content.xml'], 'odp': ['content.xml'], 'ott': ['content.xml'],
                'xlsx': ['xl/sharedStrings.xml'], 'xlsm': ['xl/sharedStrings.xml'],
            }
            values = []
            for member in roots.get(extension, []):
                xml = read_xml(archive, member)
                if xml is not None:
                    values.extend(value.strip() for value in xml.itertext() if value.strip())
            if values:
                result['content'] = ' '.join(values)
    return result


def extract(root, path, extension, fields, mounts):
    if not fields <= SUPPORTED_METADATA.get(extension, set()):
        return {}
    persistent = not fields & {'content', 'archive_names', 'sender', 'recipient'}
    with open_indexed(root, path, mounts) as source:
        details = os.fstat(source.fileno())
        key = (details.st_dev, details.st_ino, details.st_mtime_ns, details.st_size,
               extension, tuple(sorted(fields)))
        if persistent:
            with _cache_lock:
                cached = _cache.get(key)
                if cached is not None:
                    _cache.move_to_end(key)
                    return cached
        data = source.read(MAX_BYTES)
    if extension in TEXT_FORMATS:
        wide = data.startswith((b'\xff\xfe', b'\xfe\xff'))
        if not wide and b'\x00' in data:
            return {}
        result = {'content': data.decode('utf-16' if wide else 'utf-8-sig', errors='replace')}
    elif extension in MEDIA_FORMATS:
        result = probe_media(data, extension)
    elif extension in IMAGE_FORMATS:
        result = probe_image(data, extension)
    elif extension == 'eml':
        mail = BytesHeaderParser(policy=policy.default).parsebytes(data[:65536])
        result = {field: str(mail[key]) for field, key in {
            'sender': 'From', 'recipient': 'To', 'subject': 'Subject', 'title': 'Subject',
        }.items() if mail[key] is not None}
    elif details.st_size <= len(data):
        try:
            result = zip_metadata(data, fields, extension)
        except (ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile, ElementTree.ParseError):
            return {}
    else:
        return {}
    if persistent and result:
        with _cache_lock:
            _cache[key] = result
            if len(_cache) > 128:
                _cache.popitem(last=False)
    return result


def test_extracted(values, atom):
    import operator
    value = values.get(atom.field)
    if atom.operation == 'unknown':
        return value is None
    if value is None:
        return False
    if atom.field not in DEFERRED_NUMERIC:
        return matches(value, atom.operation, atom.value, atom.flags)
    if atom.operation == 'closed_range':
        return atom.value[0] <= value <= atom.value[1]
    compare = {'=': operator.eq, '!=': operator.ne, '>': operator.gt, '<': operator.lt,
               '>=': operator.ge, '<=': operator.le}
    return compare[atom.operation](value, atom.value)
