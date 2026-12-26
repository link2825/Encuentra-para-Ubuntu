import queue
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import engine
import gui_gtk4


class StoreSearchTests(unittest.TestCase):
    def test_slow_store_never_queues_old_queries_ahead_of_local_search(self):
        app = gui_gtk4.Encuentra()
        query = 'consulta1'
        app.entry = SimpleNamespace(get_text=lambda: query)
        app.details = SimpleNamespace(set_visible=lambda _: None)
        app.status = SimpleNamespace(set_text=lambda _: None)
        app.render = app.update_panel = lambda: None
        callbacks = queue.Queue()
        entered = queue.Queue()
        allow_first = threading.Event()

        def slow_store(text):
            entered.put(text)
            if text != 'consulta8':
                allow_first.wait(3)
            return [(text, '')]

        try:
            with TemporaryDirectory() as directory, \
                    patch.multiple(engine, DATA=Path(directory), CONFIG=Path(directory) / 'config.json'), \
                    patch.object(app, 'find_store', side_effect=slow_store), \
                    patch.object(gui_gtk4, 'Gio', SimpleNamespace(AppInfo=SimpleNamespace(get_all=lambda: []))), \
                    patch.object(gui_gtk4, 'GLib', SimpleNamespace(
                        source_remove=lambda _: None, timeout_add=lambda *_: 1, SOURCE_REMOVE=False,
                        idle_add=lambda callback, *args: callbacks.put((callback, args)))), \
                    patch.object(gui_gtk4.shutil, 'which', return_value='/fixture/snap'):
                with engine.database() as db:
                    db.execute('INSERT INTO files VALUES(?,?,?,?,?,?)',
                               (directory, directory + '/local.pdf', 'local.pdf', 'local.pdf', 'pdf', 1))
                engine.save({'roots': [{'path': directory}]})
                app.changed()
                app.dispatch(query, False)
                self.assertTrue(entered.empty(), 'La tienda recibió texto sin permiso')
                engine.save({'roots': [{'path': directory}], 'store_search': True})
                app.changed()
                self.assertTrue(entered.empty(), 'La tienda no esperó la pausa al escribir')
                app.dispatch(query, False)
                self.assertEqual(entered.get(timeout=1), 'consulta1')
                for number in range(2, 9):
                    query = f'consulta{number}'
                    app.changed()
                    app.dispatch(query, False)

                rows, _, _ = app.pool.submit(app.lookup, 'local', False).result(timeout=1)
                self.assertEqual([row[1] for row in rows], ['local.pdf'])
                self.assertTrue(entered.empty(), 'Se ejecutaron consultas de tienda obsoletas')
                allow_first.set()

                while app.shop != [('consulta8', '')]:
                    callback, args = callbacks.get(timeout=1)
                    callback(*args)
                self.assertEqual(entered.get_nowait(), 'consulta8')
                self.assertTrue(entered.empty())
                self.assertEqual(app.shop, [('consulta8', '')])
        finally:
            allow_first.set()
            app.pool.shutdown()
            app.remote_metadata_pool.shutdown()
            app.store_pool.shutdown()
