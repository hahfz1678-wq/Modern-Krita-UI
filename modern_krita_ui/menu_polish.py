# -*- coding: utf-8 -*-
"""Memunculkan kembali teks header section pada QMenu (yang diabaikan QStyleSheetStyle Qt5)."""

from .qt_compat import (
    QBitmap,
    QMenu,
    QObject,
    QPainter,
    QRectF,
    QWidget,
    QLabel,
    QVBoxLayout,
    QWidgetAction,
    EVENT_RESIZE,
    EVENT_SHOW,
    QT_COLOR0,
    QT_COLOR1,
    NO_PEN,
)

_KEEP_ALIVE = {}


def _apply_menu_corner_mask(menu, radius=6.0, hook=None):
    if menu is None:
        return
    try:
        w = menu.width()
        h = menu.height()
        if w < 16 or h < 16:
            return
        if hook is not None and hook.last_mask_size == (w, h):
            return
        bmp = QBitmap(w, h)
        bmp.fill(QT_COLOR0)
        painter = QPainter(bmp)
        try:
            painter.setPen(NO_PEN)
            painter.setBrush(QT_COLOR1)
            painter.drawRoundedRect(QRectF(0.0, 0.0, float(w), float(h)), float(radius), float(radius))
        finally:
            if painter.isActive():
                painter.end()
        menu.setMask(bmp)
        if hook is not None:
            hook.last_mask_size = (w, h)
    except RuntimeError:
        pass


def _build_section_widget(menu, title_text, with_divider):
    container = QWidget(menu)
    container.setObjectName("animoiaMenuSectionContainer")

    layout = QVBoxLayout(container)
    top_margin = 5 if with_divider else 2
    layout.setContentsMargins(6, top_margin, 6, 2)
    layout.setSpacing(4)

    if with_divider:
        line = QWidget(container)
        line.setObjectName("animoiaMenuSectionLine")
        line.setFixedHeight(1)
        layout.addWidget(line)

    label = QLabel(title_text, container)
    label.setObjectName("animoiaMenuSectionLabel")
    layout.addWidget(label)
    return container


def _ensure_section_headers(menu):
    if menu is None:
        return 0

    added = 0
    try:
        actions = list(menu.actions())
    except Exception:
        return 0

    seen_item_above = False
    prev_was_section = False

    for act in actions:
        try:
            obj_name = act.objectName()
        except Exception:
            continue

        if obj_name == "animoiaMenuSectionAction":
            seen_item_above = True
            prev_was_section = True
            continue

        try:
            is_sep = act.isSeparator()
            text = act.text().strip() if act.text() else ""
        except Exception:
            prev_was_section = False
            continue

        if is_sep and text:
            if prev_was_section:
                act.setProperty("_animoia_hidden_sep", True)
                act.setVisible(False)
                seen_item_above = True
                prev_was_section = False
                continue

            wa = QWidgetAction(menu)
            wa.setObjectName("animoiaMenuSectionAction")
            wa.setDefaultWidget(_build_section_widget(menu, text, with_divider=seen_item_above))
            menu.insertAction(act, wa)
            act.setProperty("_animoia_hidden_sep", True)
            act.setVisible(False)
            seen_item_above = True
            prev_was_section = False
            added += 1
        else:
            prev_was_section = False
            try:
                if act.isVisible():
                    seen_item_above = True
            except Exception:
                pass

    return added


class _MenuPolishHook(QObject):
    def __init__(self, menu):
        super().__init__(menu)
        self.last_mask_size = None

    def on_about_to_show(self):
        try:
            menu = self.parent()
            _ensure_section_headers(menu)
            _apply_menu_corner_mask(menu, hook=self)
        except RuntimeError:
            pass

    def eventFilter(self, obj, event):
        try:
            menu = self.parent()
            if menu is not None and obj == menu:
                etype = event.type()
                if etype == EVENT_SHOW or etype == EVENT_RESIZE:
                    _apply_menu_corner_mask(menu, hook=self)
        except RuntimeError:
            pass
        return False


def _belongs_to_root(widget, root_widget):
    if root_widget is None:
        return True
    try:
        return widget is root_widget or root_widget.isAncestorOf(widget)
    except RuntimeError:
        return False


def detach_menu_section_polish(root_widget=None):
    removed = 0
    for key, hook in list(_KEEP_ALIVE.items()):
        try:
            menu = hook.parent()
        except RuntimeError:
            _KEEP_ALIVE.pop(key, None)
            continue
        if menu is not None and not _belongs_to_root(menu, root_widget):
            continue
        _KEEP_ALIVE.pop(key, None)
        try:
            if menu is not None:
                try:
                    menu.removeEventFilter(hook)
                except RuntimeError:
                    pass
                menu.clearMask()
                try:
                    menu.aboutToShow.disconnect(hook.on_about_to_show)
                except (TypeError, RuntimeError):
                    pass
                for act in list(menu.actions()):
                    if act.objectName() == "animoiaMenuSectionAction":
                        menu.removeAction(act)
                        act.deleteLater()
                        removed += 1
                    elif act.property("_animoia_hidden_sep"):
                        act.setVisible(True)
                        act.setProperty("_animoia_hidden_sep", None)
                menu.setProperty("_animoia_menu_hooked", None)
            hook.deleteLater()
        except RuntimeError:
            pass
    return removed


def apply_menu_section_polish(root_widget):
    if root_widget is None:
        return 0

    total = 0
    menus = []
    if isinstance(root_widget, QMenu):
        menus.append(root_widget)
    try:
        menus.extend(root_widget.findChildren(QMenu))
    except Exception:
        pass

    for menu in menus:
        if menu is None:
            continue
        try:
            if not menu.property("_animoia_menu_hooked"):
                menu.setProperty("_animoia_menu_hooked", True)
                hook = _MenuPolishHook(menu)
                menu.aboutToShow.connect(hook.on_about_to_show)
                menu.installEventFilter(hook)
                key = id(hook)
                _KEEP_ALIVE[key] = hook
                try:
                    hook.destroyed.connect(lambda _o=None, k=key: _KEEP_ALIVE.pop(k, None))
                except Exception:
                    pass
            total += _ensure_section_headers(menu)
        except Exception:
            continue

    return total