import binaryninja as bn
from .core.config import Config
from .server.http_server import MCPServer


# When true, suppress auto-start while a BinaryView is open until the user
# explicitly starts the server again. This prevents immediate re-start after stop.
_mcp_user_stopped = False


class BinaryNinjaMCP:
    def __init__(self):
        self.config = Config()
        self.server = MCPServer(self.config)

    def start_server(self, bv):
        try:
            bn.log_info(f"MCP Max start_server called with bv: {bool(bv)}")
            # Require an active BinaryView (match menu behavior)
            if bv is None:
                bn.log_debug("MCP Max start requested but no BinaryView is active; deferring")
                _show_no_bv_popup()
                return
            # Avoid duplicate starts
            if self.server and self.server.server:
                bn.log_info("MCP Max server already running; skip new start")
                # Ensure BV is set if not already
                if self.server.binary_ops.current_view is None:
                    self.server.binary_ops.current_view = bv
                else:
                    # Register any newly seen view even if server is already running
                    try:
                        self.server.binary_ops.register_view(bv)
                    except Exception:
                        pass
                _show_popup("MCP Server", "Server is already running.")
                return
            self.server.binary_ops.current_view = bv
            try:
                self.server.binary_ops.register_view(bv)
            except Exception:
                pass
            self.server.start()
            global _mcp_user_stopped
            _mcp_user_stopped = False
            bn.log_info(
                f"MCP server started successfully on http://{self.config.server.host}:{self.config.server.port}"
            )
            _set_status_indicator(True)
            _show_popup(
                "MCP Server Started",
                f"Running at http://{self.config.server.host}:{self.config.server.port}",
            )
        except Exception as e:
            bn.log_error(f"Failed to start MCP server: {str(e)}")
            _show_popup("MCP Server Error", f"Failed to start: {e}")

    def stop_server(self, bv):
        try:
            # If not running, inform the user
            if not (self.server and self.server.server):
                bn.log_info("MCP Max server stop requested but server is not running")
                _show_popup("MCP Server", "Server is not running.")
                return
            global _mcp_user_stopped
            _mcp_user_stopped = True
            self.server.binary_ops.current_view = None
            self.server.stop()
            bn.log_info("Binary Ninja MCP Max plugin stopped successfully")
            _set_status_indicator(False)
            _show_popup("MCP Server Stopped", "Server has been stopped.")
        except Exception as e:
            bn.log_error(f"Failed to stop server: {str(e)}")
            _show_popup("MCP Server Error", f"Failed to stop: {e}")


plugin = BinaryNinjaMCP()


def _apply_settings_to_config():
    return


def _try_autostart_for_bv(bv):
    try:
        bn.log_debug(f"MCP Max trying autostart for bv: {bool(bv)}")
        # Respect manual stop; do not auto-start until user starts explicitly
        global _mcp_user_stopped
        if _mcp_user_stopped:
            bn.log_debug("MCP Max autostart suppressed due to manual stop")
            return
        plugin.start_server(bv)
        bn.log_debug("MCP Max autostart completed")
    except Exception as e:
        bn.log_error(f"MCP Max autostart failed: {e}")


def _show_popup(title: str, text: str, info: bool = True):
    """Disable UI popups; log message instead.

    This keeps the UX unobtrusive while preserving visibility in the log.
    """
    try:
        # Prefer informational logs; error cases are already logged elsewhere
        # at error level in their respective handlers.
        bn.log_info(f"{title}: {text}")
    except Exception:
        # As a last resort, swallow to avoid any UI disruption
        pass


def _show_no_bv_popup():
    """Show a focused popup for the 'no BinaryView' case only."""
    msg = "No BinaryView is active, please open a binary first"
    try:
        from binaryninja.interaction import (
            show_message_box,
            MessageBoxButtonSet,
            MessageBoxIcon,
        )

        show_message_box(
            "Binary Ninja MCP Max",
            msg,
            MessageBoxButtonSet.OKButtonSet,
            MessageBoxIcon.WarningIcon,
        )
    except Exception:
        # Fall back to log if UI interaction is unavailable
        try:
            bn.log_warn(msg)
        except Exception:
            pass


# ------- Status bar indicator -------
_status_button = None
_status_container = None


def _sidebar_icon_margin_default() -> int:
    """Return a reasonable UI icon size to use as horizontal margin.

    Tries to query the Qt style's toolbar icon size (commonly 24). Falls back to 24 on failure.
    """
    try:
        import binaryninjaui as ui
        from PySide6.QtWidgets import QStyle
        ctx = ui.UIContext.activeContext()
        mw = getattr(ctx, "mainWindow", None)
        mw = mw() if callable(mw) else mw
        if mw and hasattr(mw, "style"):
            st = mw.style()
            if st:
                val = int(st.pixelMetric(QStyle.PM_ToolBarIconSize))
                if val > 0:
                    return val
    except Exception:
        pass
    return 24


def _ensure_status_indicator():
    global _status_button
    try:
        import binaryninjaui as ui
        from PySide6.QtWidgets import QPushButton, QWidget, QHBoxLayout
        from PySide6.QtCore import Qt

        def _create():
            global _status_button
            if _status_button is not None:
                return
            ctx = ui.UIContext.activeContext()
            if not ctx:
                return
            mw = getattr(ctx, "mainWindow", None)
            mw = mw() if callable(mw) else mw
            if mw is None or not hasattr(mw, "statusBar"):
                return
            sb = mw.statusBar()
            if sb is None:
                return
            # Tighten status bar spacing
            try:
                sb.setContentsMargins(0, 0, 0, 0)
                if sb.layout():
                    sb.layout().setContentsMargins(0, 0, 0, 0)
                    sb.layout().setSpacing(0)
                sb.setStyleSheet("QStatusBar{padding:0;margin:0;} QStatusBar::item{margin:0;padding:0;border:0;}")
            except Exception:
                pass

            # Create a flat button as the indicator and control
            _status_button = QPushButton()
            _status_button.setObjectName("mcpStatusButton")
            _status_button.setFlat(True)
            _status_button.setCursor(Qt.PointingHandCursor)
            _status_button.setToolTip("Click to start/stop MCP server")
            _status_button.setContentsMargins(0, 0, 0, 0)
            _status_button.setStyleSheet("margin:0; padding:0 6px; border:0; border-radius:1px;")

            # Wrap the button in a container with side margins so the margin area is unclickable
            m = _sidebar_icon_margin_default()
            container = QWidget()
            container.setObjectName("mcpStatusContainer")
            lay = QHBoxLayout(container)
            lay.setContentsMargins(m, 0, 3, 0)  # left margin = icon size + 1; right margin = 3px
            lay.setSpacing(0)
            lay.addWidget(_status_button)
            global _status_container
            _status_container = container

            # Set initial visible state so the indicator shows up immediately
            try:
                running_now = bool(plugin.server and plugin.server.server)
            except Exception:
                running_now = False
            if running_now:
                _status_button.setText("🟢 MCP: Running")
                _status_button.setStyleSheet("margin:0; padding:0 6px; border:0; border-radius:2px;")
            else:
                _status_button.setText("🔴 MCP: Stopped")
                _status_button.setStyleSheet("margin:0; padding:0 6px; border:0; border-radius:2px;")

            # Click handler to toggle server state
            def _on_click():
                try:
                    running = bool(plugin.server and plugin.server.server)
                    if running:
                        plugin.stop_server(None)
                    else:
                        # Acquire active BinaryView for start
                        try:
                            from binaryninjaui import UIContext
                            ctx = UIContext.activeContext()
                            bv = None
                            if ctx:
                                vf = ctx.getCurrentViewFrame()
                                if vf and hasattr(vf, "getCurrentBinaryView"):
                                    bv = vf.getCurrentBinaryView()
                        except Exception:
                            bv = None
                        if not bv:
                            _show_no_bv_popup()
                            return
                        plugin.start_server(bv)
                finally:
                    _set_status_indicator(bool(plugin.server and plugin.server.server))

            _status_button.clicked.connect(_on_click)

            # Place slightly to the right (not the far-right): index 1
            try:
                sb.insertWidget(1, container, 0)
            except Exception:
                try:
                    sb.addWidget(container)
                except Exception:
                    sb.addPermanentWidget(container)

        # Ensure we run on UI thread if available
        try:
            from binaryninjaui import execute_on_main_thread
            execute_on_main_thread(_create)
        except Exception:
            _create()
    except Exception:
        pass


def _set_status_indicator(running: bool):
    try:
        import binaryninjaui as ui
        def _update():
            _ensure_status_indicator()
            if _status_button is None:
                return
            if running:
                _status_button.setText("🟢 MCP: Running")
                _status_button.setStyleSheet("margin:0; padding:0 6px; border:0; border-radius:1px;")
            else:
                _status_button.setText("🔴 MCP: Stopped")
                _status_button.setStyleSheet("margin:0; padding:0 6px; border:0; border-radius:1px;")

        try:
            from binaryninjaui import execute_on_main_thread
            execute_on_main_thread(_update)
        except Exception:
            _update()
    except Exception:
        pass


def _ensure_status_indicator_once():
    """Ensure status indicator exists, called only when needed."""
    try:
        bn.log_debug("MCP Max status indicator creation disabled to prevent crashes")
        # Disabled to prevent UI initialization crashes
        # _ensure_status_indicator()
        # running = bool(plugin.server and plugin.server.server)
        # _set_status_indicator(running)
        # bn.log_debug(f"MCP Max status indicator updated: running={running}")
    except Exception as e:
        bn.log_debug(f"MCP Max status indicator error: {e}")


def _schedule_status_init():
    """Ensure the status control appears once after UI is ready."""
    try:
        bn.log_debug("MCP Max scheduling status init")
        import binaryninjaui as ui
        from PySide6.QtCore import QTimer

        def _init_once():
            try:
                bn.log_debug("MCP Max status init timer fired")
                _ensure_status_indicator_once()
            except Exception as e:
                bn.log_debug(f"MCP Max status init error: {e}")

        # Single delayed initialization
        try:
            from binaryninjaui import execute_on_main_thread
            execute_on_main_thread(lambda: QTimer.singleShot(1000, _init_once))
            bn.log_debug("MCP Max status init timer scheduled")
        except Exception as e:
            bn.log_debug(f"MCP Max status init scheduling error: {e}")
    except Exception as e:
        bn.log_debug(f"MCP Max _schedule_status_init error: {e}")


def _sync_current_bv():
    """Sync current BinaryView from UI context when needed."""
    try:
        ops = plugin.server.binary_ops if (plugin.server and plugin.server.binary_ops) else None
        if not ops:
            bn.log_debug("MCP Max _sync_current_bv: no ops")
            return
        if ops.current_view is not None:
            bn.log_debug("MCP Max _sync_current_bv: already has current_view")
            return

        bn.log_debug("MCP Max _sync_current_bv: syncing...")
        # Only adopt a UI-active view if there is no current selection
        try:
            from binaryninjaui import UIContext
            act_ctx = UIContext.activeContext()
            act_bv = None
            if act_ctx:
                vf = act_ctx.getCurrentViewFrame()
                if vf and hasattr(vf, 'getCurrentBinaryView'):
                    act_bv = vf.getCurrentBinaryView()
            if act_bv:
                ops.current_view = act_bv
                ops.register_view(act_bv)
                bn.log_debug("MCP Max _sync_current_bv: synced successfully")
        except Exception as e:
            bn.log_debug(f"MCP Max _sync_current_bv error: {e}")
    except Exception as e:
        bn.log_debug(f"MCP Max _sync_current_bv outer error: {e}")


# UI notifications disabled to prevent crashes during initialization
try:
    bn.log_info("MCP Max UI notifications disabled to prevent crashes")
    bn.log_info("MCP Max status: server={}, binary_ops={}".format(
        bool(plugin.server), bool(plugin.server.binary_ops if plugin.server else False)))
    # UI manipulation disabled - too risky during plugin initialization
except Exception as e:
    bn.log_debug(f"MCP Max UI setup skipped: {e}")

# Autostart disabled to prevent UI initialization issues
try:
    bn.log_debug("MCP Max autostart disabled to prevent crashes")
    # UI-dependent autostart disabled during plugin initialization
except Exception as e:
    bn.log_debug(f"MCP Max autostart setup skipped: {e}")

def _is_server_running() -> bool:
    try:
        return bool(plugin.server and plugin.server.server)
    except Exception:
        return False


def _can_start(bv) -> bool:  # bv required by BN predicate signature
    return (bv is not None) and (not _is_server_running())


def _can_stop(bv) -> bool:
    return _is_server_running()


# Register menu actions (always visible)
try:
    bn.PluginCommand.register(
        "MCP Server\\Start MCP Server",
        "Start the Binary Ninja MCP server",
        plugin.start_server,
    )
    bn.PluginCommand.register(
        "MCP Server\\Stop MCP Server",
        "Stop the Binary Ninja MCP server",
        plugin.stop_server,
    )
    bn.log_info("MCP Max menu commands registered")
except Exception as e:
    bn.log_error(f"MCP Max failed to register menu commands: {e}")

bn.log_info("Binary Ninja MCP plugin loaded successfully")
bn.log_info("MCP Max: Plugin initialization complete")

# Auto-start and settings UI removed

# One-time MCP client auto-setup: install bridge entry into popular MCP clients
try:
    bn.log_debug("MCP Max running auto-setup")
    from .utils.auto_setup import install_mcp_clients
    result = install_mcp_clients(quiet=True)
    bn.log_info(f"MCP Max auto-setup completed: {result} configs modified")
except Exception as e:
    # Best-effort; ignore failures to avoid disrupting plugin load
    bn.log_debug(f"MCP Max auto-setup failed: {e}")

# BinaryView event registration removed - too aggressive and causes crashes
