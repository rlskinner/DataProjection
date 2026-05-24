from PyQt6.QtWidgets import QWidget, QPushButton, QHBoxLayout
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QPainterPath
from PyQt6.QtCore import QSize, pyqtSignal, Qt


class ProcessController(QWidget):
    """A small control panel for an animation process.

    The controller exposes run/pause toggling and a single-step action.
    Public-domain VCR-style icons are generated at runtime.
    """

    runRequested = pyqtSignal()
    pauseRequested = pyqtSignal()
    stepRequested = pyqtSignal()

    def __init__(self, parent=None, icon_size: int = 28):
        super().__init__(parent)

        self._is_running = False
        self._icon_size = QSize(icon_size, icon_size)

        self._run_pause_button = QPushButton()
        self._run_pause_button.setIcon(self._create_play_icon())
        self._run_pause_button.setIconSize(self._icon_size)
        self._run_pause_button.setToolTip("Run / Pause")
        self._run_pause_button.setCheckable(True)
        self._run_pause_button.clicked.connect(self._on_run_pause_clicked)

        self._step_button = QPushButton()
        self._step_button.setIcon(self._create_step_icon())
        self._step_button.setIconSize(self._icon_size)
        self._step_button.setToolTip("Step")
        self._step_button.clicked.connect(self._on_step_clicked)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._run_pause_button)
        layout.addWidget(self._step_button)
        self.setLayout(layout)

    def is_running(self) -> bool:
        return self._is_running

    def set_running(self, running: bool) -> None:
        self._run_pause_button.setChecked(running)
        self._update_run_pause_state(running)

    def _on_run_pause_clicked(self, checked: bool) -> None:
        self._update_run_pause_state(checked)
        if checked:
            self.runRequested.emit()
        else:
            self.pauseRequested.emit()

    def _on_step_clicked(self) -> None:
        self.stepRequested.emit()

    def _update_run_pause_state(self, running: bool) -> None:
        self._is_running = running
        if running:
            self._run_pause_button.setIcon(self._create_pause_icon())
            self._run_pause_button.setToolTip("Pause")
        else:
            self._run_pause_button.setIcon(self._create_play_icon())
            self._run_pause_button.setToolTip("Run")

    def _create_icon(self, draw_func):
        pixmap = QPixmap(self._icon_size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0))
        draw_func(painter)
        painter.end()
        return QIcon(pixmap)

    def _create_play_icon(self) -> QIcon:
        def draw(painter: QPainter) -> None:
            path = QPainterPath()
            path.moveTo(8, 6)
            path.lineTo(self._icon_size.width() - 8, self._icon_size.height() / 2)
            path.lineTo(8, self._icon_size.height() - 6)
            path.closeSubpath()
            painter.drawPath(path)

        return self._create_icon(draw)

    def _create_pause_icon(self) -> QIcon:
        def draw(painter: QPainter) -> None:
            bar_width = 6
            spacing = 6
            left_x = 8
            right_x = left_x + bar_width + spacing
            rect_left = QPainterPath()
            rect_left.addRoundedRect(left_x, 6, bar_width, self._icon_size.height() - 12, 2, 2)
            rect_right = QPainterPath()
            rect_right.addRoundedRect(right_x, 6, bar_width, self._icon_size.height() - 12, 2, 2)
            painter.drawPath(rect_left)
            painter.drawPath(rect_right)

        return self._create_icon(draw)

    def _create_step_icon(self) -> QIcon:
        def draw(painter: QPainter) -> None:
            bar_width = 6
            bar_path = QPainterPath()
            bar_path.addRoundedRect(6, 6, bar_width, self._icon_size.height() - 12, 2, 2)
            painter.drawPath(bar_path)

            arrow_path = QPainterPath()
            left = 6 + bar_width + 6
            arrow_path.moveTo(left, 6)
            arrow_path.lineTo(self._icon_size.width() - 6, self._icon_size.height() / 2)
            arrow_path.lineTo(left, self._icon_size.height() - 6)
            arrow_path.closeSubpath()
            painter.drawPath(arrow_path)

        return self._create_icon(draw)
