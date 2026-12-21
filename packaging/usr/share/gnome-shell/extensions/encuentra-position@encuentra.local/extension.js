import Meta from 'gi://Meta';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const APP_ID = 'local.encuentra.Gtk4';

export default class EncuentraPosition extends Extension {
    enable() {
        this._mapId = global.window_manager.connect_after('map', (_manager, actor) => {
            const window = actor.get_meta_window();
            if (!window || window.get_title() !== 'Encuentra' ||
                window.get_window_type() !== Meta.WindowType.NORMAL ||
                window.get_transient_for() || window.is_fullscreen() ||
                (window.get_gtk_application_id() !== APP_ID && window.get_wm_class() !== APP_ID))
                return;

            const frame = window.get_frame_rect();
            const area = window.get_work_area_current_monitor();
            if (area.height <= 0)
                return;

            // Keep the quarter-screen position whenever the whole window fits.
            const offset = Math.max(0, Math.min(Math.round(area.height / 4), area.height - frame.height));
            window.move_frame(false, frame.x, area.y + offset);
        });
    }

    disable() {
        global.window_manager.disconnect(this._mapId);
        this._mapId = null;
    }
}
