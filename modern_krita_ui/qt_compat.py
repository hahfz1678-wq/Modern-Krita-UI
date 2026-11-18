# -*- coding: utf-8 -*-
"""Lapisan kompatibilitas Qt untuk Krita 5.3 (PyQt5) dan Krita 6 (PyQt6)."""

try:
    from PyQt5.QtCore import (
        QT_VERSION_STR,
        PYQT_VERSION_STR,
        Qt,
        QEvent,
        QObject,
        QPoint,
        QRectF,
        QSize,
        QTimer,
        QFileSystemWatcher,
    )
    from PyQt5.QtGui import QBitmap, QColor, QCursor, QFont, QPalette, QPainter, QPainterPath, QPen
    from PyQt5.QtWidgets import (
        QApplication,
        QWidget,
        QMainWindow,
        QDialog,
        QFrame,
        QTabBar,
        QToolBar,
        QToolButton,
        QPushButton,
        QDockWidget,
        QAbstractItemView,
        QAbstractButton,
        QAbstractSpinBox,
        QCheckBox,
        QRadioButton,
        QSlider,
        QComboBox,
        QSpinBox,
        QDoubleSpinBox,
        QLineEdit,
        QLabel,
        QMenu,
        QMenuBar,
        QMessageBox,
        QColorDialog,
        QStyleFactory,
        QVBoxLayout,
        QHBoxLayout,
        QGridLayout,
        QWidgetAction,
    )
    QT_MAJOR = 5
    WA_TRANSPARENT_FOR_MOUSE = Qt.WA_TransparentForMouseEvents
    WA_SET_FONT = Qt.WA_SetFont
    NO_FOCUS = Qt.NoFocus
    PAINTER_ANTIALIASING = QPainter.Antialiasing
    ROUND_CAP = Qt.RoundCap
    ROUND_JOIN = Qt.RoundJoin
    EVENT_RESIZE = QEvent.Resize
    EVENT_SHOW = QEvent.Show
    EVENT_MOUSE_MOVE = QEvent.MouseMove
    EVENT_LEAVE = QEvent.Leave
    EVENT_MOUSE_BUTTON_RELEASE = QEvent.MouseButtonRelease
    EVENT_WHEEL = QEvent.Wheel
    EVENT_APP_PALETTE_CHANGE = QEvent.ApplicationPaletteChange
    DISPLAY_ROLE = Qt.DisplayRole
    CHECK_STATE_ROLE = Qt.CheckStateRole
    PALETTE_ACTIVE = QPalette.Active
    PALETTE_HIGHLIGHT = QPalette.Highlight
    QT_COLOR0 = Qt.color0
    QT_COLOR1 = Qt.color1
    NO_PEN = Qt.NoPen
except ImportError:
    from PyQt6.QtCore import (
        QT_VERSION_STR,
        PYQT_VERSION_STR,
        Qt,
        QEvent,
        QObject,
        QPoint,
        QRectF,
        QSize,
        QTimer,
        QFileSystemWatcher,
    )
    from PyQt6.QtGui import QBitmap, QColor, QCursor, QFont, QPalette, QPainter, QPainterPath, QPen
    from PyQt6.QtWidgets import (
        QApplication,
        QWidget,
        QMainWindow,
        QDialog,
        QFrame,
        QTabBar,
        QToolBar,
        QToolButton,
        QPushButton,
        QDockWidget,
        QAbstractItemView,
        QAbstractButton,
        QAbstractSpinBox,
        QCheckBox,
        QRadioButton,
        QSlider,
        QComboBox,
        QSpinBox,
        QDoubleSpinBox,
        QLineEdit,
        QLabel,
        QMenu,
        QMenuBar,
        QMessageBox,
        QColorDialog,
        QStyleFactory,
        QVBoxLayout,
        QHBoxLayout,
        QGridLayout,
        QWidgetAction,
    )
    QT_MAJOR = 6
    WA_TRANSPARENT_FOR_MOUSE = Qt.WidgetAttribute.WA_TransparentForMouseEvents
    WA_SET_FONT = Qt.WidgetAttribute.WA_SetFont
    NO_FOCUS = Qt.FocusPolicy.NoFocus
    PAINTER_ANTIALIASING = QPainter.RenderHint.Antialiasing
    ROUND_CAP = Qt.PenCapStyle.RoundCap
    ROUND_JOIN = Qt.PenJoinStyle.RoundJoin
    EVENT_RESIZE = QEvent.Type.Resize
    EVENT_SHOW = QEvent.Type.Show
    EVENT_MOUSE_MOVE = QEvent.Type.MouseMove
    EVENT_LEAVE = QEvent.Type.Leave
    EVENT_MOUSE_BUTTON_RELEASE = QEvent.Type.MouseButtonRelease
    EVENT_WHEEL = QEvent.Type.Wheel
    EVENT_APP_PALETTE_CHANGE = QEvent.Type.ApplicationPaletteChange
    DISPLAY_ROLE = Qt.ItemDataRole.DisplayRole
    CHECK_STATE_ROLE = Qt.ItemDataRole.CheckStateRole
    PALETTE_ACTIVE = QPalette.ColorGroup.Active
    PALETTE_HIGHLIGHT = QPalette.ColorRole.Highlight
    QT_COLOR0 = Qt.GlobalColor.color0
    QT_COLOR1 = Qt.GlobalColor.color1
    NO_PEN = Qt.PenStyle.NoPen