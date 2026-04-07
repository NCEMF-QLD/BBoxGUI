import sys
from datetime import datetime
from typing import Dict, List

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


try:
    from sqdtoolz.Drivers.SW_DCBreakoutBox_RPi import SW_DC_BBox
except ImportError:
    SW_DC_BBox = None


DISPLAY_STATES: List[str] = ["Sense", "Force", "Ground", "BNC", "Open"]
DISPLAY_TO_DRIVER: Dict[str, str] = {
    "Sense": "Psense",
    "Force": "Pforce",
    "Ground": "Pground",
    "BNC": "Pbnc",
    "Open": "Popen",
}
DRIVER_TO_DISPLAY: Dict[str, str] = {v: k for k, v in DISPLAY_TO_DRIVER.items()}

STATE_COLORS: Dict[str, str] = {
    "Sense": "#4f83ff",
    "Force": "#22aa55",
    "Ground": "#666666",
    "BNC": "#d98c00",
    "Open": "#cc3333",
}


class RealSwitchBoxController:
    """Thin wrapper around the real switch-box driver."""

    def __init__(self, address: str, instrument_name: str = "bbox"):
        if SW_DC_BBox is None:
            raise ImportError(
                "Could not import SW_DC_BBox. Update the import path near the top of this file."
            )

        self.address = address
        self.instrument_name = instrument_name
        self.dev = SW_DC_BBox(instrument_name, address)

    def get_positions(self) -> Dict[str, str]:
        positions: Dict[str, str] = {}
        for i in range(1, 17):
            port_name = f"Port{i}"
            positions[port_name] = getattr(self.dev, port_name).Position
        return positions

    def set_position(self, port_name: str, display_state: str) -> str:
        driver_state = DISPLAY_TO_DRIVER.get(display_state, display_state)
        getattr(self.dev, port_name).Position = driver_state
        return getattr(self.dev, port_name).Position

    def set_all(self, display_state: str) -> None:
        driver_state = DISPLAY_TO_DRIVER.get(display_state, display_state)
        for i in range(1, 17):
            getattr(self.dev, f"Port{i}").Position = driver_state

    def close(self) -> None:
        close_fn = getattr(self.dev, "close", None)
        if callable(close_fn):
            close_fn()


class LedIndicator(QWidget):
    def __init__(self, diameter: int = 16, parent=None):
        super().__init__(parent)
        self._diameter = diameter
        self._color = QColor("#444444")
        self.setFixedSize(diameter + 6, diameter + 6)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(self._color)
        painter.setPen(QColor("#222222"))
        painter.drawEllipse(3, 3, self._diameter, self._diameter)


class PortRowWidget(QFrame):
    def __init__(self, port_name: str, display_name: str, on_apply_clicked):
        super().__init__()
        self.port_name = port_name
        self.display_name = display_name
        self.on_apply_clicked = on_apply_clicked
        self.current_state = "Unknown"
        self._build_ui()

    def _build_ui(self):
        self.setObjectName("portRow")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(14)

        self.port_label = QLabel(self.display_name)
        self.port_label.setMinimumWidth(70)
        self.port_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.port_label)

        self.led = LedIndicator()
        layout.addWidget(self.led)

        self.current_label = QLabel("Unknown")
        self.current_label.setMinimumWidth(90)
        self.current_label.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.current_label)

        new_label = QLabel("New:")
        new_label.setMinimumWidth(35)
        layout.addWidget(new_label)

        self.combo = QComboBox()
        self.combo.addItems(DISPLAY_STATES)
        self.combo.setMinimumWidth(120)
        self.combo.currentTextChanged.connect(self._on_selection_changed)
        layout.addWidget(self.combo)

        self.apply_btn = QPushButton("Apply")
        self.apply_btn.setMinimumWidth(80)
        self.apply_btn.clicked.connect(lambda: self.on_apply_clicked(self.port_name))
        self.apply_btn.setEnabled(False)
        layout.addWidget(self.apply_btn)

        layout.addStretch()

    def _on_selection_changed(self):
        self.apply_btn.setEnabled(self.combo.currentText() != self.current_state)

    def update_state(self, driver_state: str) -> None:
        display_state = DRIVER_TO_DISPLAY.get(driver_state, driver_state)
        self.current_state = display_state
        self.current_label.setText(display_state)
        self.combo.setCurrentText(display_state)
        self.led.set_color(STATE_COLORS.get(display_state, "#444444"))
        self.apply_btn.setEnabled(False)

    def selected_state(self) -> str:
        return self.combo.currentText()


class MainWindow(QMainWindow):
    def __init__(self, controller, connection_label: str):
        super().__init__()
        self.controller = controller
        self.connection_label = connection_label
        self.port_rows: Dict[str, PortRowWidget] = {}
        self.setWindowTitle("DC SMU Switch Box")
        self.resize(1080, 860)
        self._build_ui()
        self.refresh_positions(initial=True)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)

        header = QFrame()
        header.setObjectName("headerCard")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 14, 16, 14)

        title_wrap = QVBoxLayout()

        title = QLabel("DC SMU Switch Box")
        title.setObjectName("mainTitle")
        title_wrap.addWidget(title)

        conn_row = QHBoxLayout()
        conn_row.setSpacing(8)

        self.connection_led = LedIndicator(diameter=12)
        self.connection_led.set_color("#d97706")  # amber at startup
        conn_row.addWidget(self.connection_led, alignment=Qt.AlignVCenter)

        self.connection_status_label = QLabel("Connecting...")
        self.connection_status_label.setObjectName("subTitle")
        conn_row.addWidget(self.connection_status_label)

        conn_row.addSpacing(10)

        subtitle = QLabel(self.connection_label)
        subtitle.setObjectName("subTitle")
        conn_row.addWidget(subtitle)

        conn_row.addStretch()
        title_wrap.addLayout(conn_row)

        header_layout.addLayout(title_wrap)
        header_layout.addStretch()

        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("statusLabel")
        header_layout.addWidget(self.status_label)
        outer.addWidget(header)

        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)

        backend_label = QLabel("Backend:")
        backend_label.setObjectName("toolbarStrong")
        toolbar_layout.addWidget(backend_label)

        backend_value = QLabel("Real instrument")
        backend_value.setObjectName("toolbarMuted")
        toolbar_layout.addWidget(backend_value)
        toolbar_layout.addSpacing(18)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_positions)
        toolbar_layout.addWidget(refresh_btn)

        ground_btn = QPushButton("Set All → Ground")
        ground_btn.clicked.connect(lambda: self.set_all("Ground"))
        toolbar_layout.addWidget(ground_btn)

        open_btn = QPushButton("Set All → Open")
        open_btn.clicked.connect(lambda: self.set_all("Open"))
        toolbar_layout.addWidget(open_btn)

        toolbar_layout.addStretch()
        outer.addWidget(toolbar)

        control_box = QGroupBox("Port Control")
        control_layout = QVBoxLayout(control_box)
        control_layout.setContentsMargins(12, 14, 12, 12)

        # header_row = QHBoxLayout()
        # cols = [("BNC", 70), ("", 22), ("Current State", 90), ("New State", 160), ("", 80)]
        # for text, width in cols:
        #     lbl = QLabel(text)
        #     lbl.setMinimumWidth(width)
        #     lbl.setObjectName("tableHeader")
        #     header_row.addWidget(lbl)
        # header_row.addStretch()
        # control_layout.addLayout(header_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        rows_holder = QWidget()
        rows_layout = QVBoxLayout(rows_holder)
        rows_layout.setSpacing(8)
        rows_layout.setContentsMargins(0, 0, 0, 0)

        self._add_group(rows_layout, "Direct", range(1, 13))
        self._add_group(rows_layout, "Through", range(13, 17))
        rows_layout.addStretch()

        scroll.setWidget(rows_holder)
        control_layout.addWidget(scroll)
        outer.addWidget(control_box, stretch=1)

        log_box = QGroupBox("Event Log")
        log_layout = QVBoxLayout(log_box)
        log_layout.setContentsMargins(12, 14, 12, 12)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        log_layout.addWidget(self.log)
        outer.addWidget(log_box, stretch=0)

        self.append_log("Opening connection...")
        self._apply_styles()

    def _add_group(self, layout: QVBoxLayout, title: str, port_range):
        group = QLabel(title)
        group.setObjectName("groupHeader")
        layout.addWidget(group)

        for i in port_range:
            port_name = f"Port{i}"
            display_name = f"BNC {i}"
            row = PortRowWidget(port_name, display_name, self.apply_selected_state)
            layout.addWidget(row)
            self.port_rows[port_name] = row

    def _apply_styles(self):
        self.setStyleSheet(
            """
            QWidget {
                background: #eef2f7;
                color: #1f2937;
                font-size: 10pt;
            }
            QFrame#headerCard {
                background: #dde7f5;
                border: 1px solid #c9d3e1;
                border-radius: 14px;
            }
            QLabel#mainTitle {
                font-size: 16pt;
                font-weight: 700;
                background: transparent;
            }
            QLabel#subTitle {
                color: #5b6472;
                font-size: 9pt;
                background: transparent;
            }
            QLabel#statusLabel {
                font-weight: 600;
                background: transparent;
            }
            QFrame#toolbar {
                background: transparent;
            }
            QLabel#toolbarStrong {
                font-weight: 600;
            }
            QLabel#toolbarMuted {
                color: #5b6472;
            }
            QGroupBox {
                background: #ffffff;
                border: 1px solid #c9d3e1;
                border-radius: 14px;
                margin-top: 10px;
                font-weight: 700;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 14px;
                padding: 0 6px 0 6px;
                color: #1f2937;
                background: #ffffff;
            }
            QLabel#tableHeader {
                color: #5b6472;
                font-weight: 600;
                background: transparent;
            }
            QLabel#groupHeader {
                background: #e8eef8;
                border-radius: 10px;
                padding: 7px 10px;
                font-weight: 700;
            }
            QFrame#portRow {
                background: #fbfdff;
                border: 1px solid #d7deea;
                border-radius: 12px;
            }
            QPushButton {
                background: #d9e6f7;
                border: none;
                border-radius: 10px;
                padding: 7px 12px;
                font-weight: 600;
                min-height: 18px;
            }
            QPushButton:hover:!disabled {
                background: #c9d9f0;
            }
            QPushButton:disabled {
                background: #edf2f7;
                color: #8a94a6;
            }
            QComboBox {
                background: #ffffff;
                border: 1px solid #c9d3e1;
                border-radius: 10px;
                padding: 6px 10px;
            }
            QComboBox::drop-down {
                border: none;
                width: 24px;
            }
            QPlainTextEdit {
                background: #f8fafc;
                border: 1px solid #d7deea;
                border-radius: 10px;
                padding: 6px;
            }
            QScrollArea {
                border: none;
                background: transparent;
            }
            """
        )

    def append_log(self, text: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{timestamp}] {text}")

    def refresh_positions(self, initial: bool = False) -> None:
        try:
            positions = self.controller.get_positions()
            for port_name, state in positions.items():
                self.port_rows[port_name].update_state(state)

            self.connection_led.set_color("#22aa55")
            self.connection_status_label.setText("Connected")
            self.status_label.setText("Refreshed")

            if initial:
                self.append_log("Connected | Current switch states loaded successfully.")
            else:
                self.append_log("Refreshed all port states.")
        except Exception as exc:
            self.status_label.setText("Error")
            self.connection_led.set_color("#cc3333")
            self.connection_status_label.setText("Connection error")
            QMessageBox.critical(self, "Refresh failed", str(exc))

    def apply_selected_state(self, port_name: str) -> None:
        try:
            new_state = self.port_rows[port_name].selected_state()
            actual_state = self.controller.set_position(port_name, new_state)
            self.port_rows[port_name].update_state(actual_state)

            self.connection_led.set_color("#22aa55")
            self.connection_status_label.setText("Connected")

            display_name = port_name.replace("Port", "BNC ")
            display_state = DRIVER_TO_DISPLAY.get(actual_state, actual_state)
            self.status_label.setText(f"{display_name} → {display_state}")
            self.append_log(f"Set {display_name} to {display_state}.")
        except Exception as exc:
            self.status_label.setText("Error")
            self.connection_led.set_color("#cc3333")
            self.connection_status_label.setText("Connection error")
            QMessageBox.critical(self, "Set failed", str(exc))

    def set_all(self, state: str) -> None:
        try:
            self.controller.set_all(state)
            self.refresh_positions()
            self.connection_led.set_color("#22aa55")
            self.connection_status_label.setText("Connected")
            self.status_label.setText(f"All BNCs → {state}")
            self.append_log(f"Set all BNCs to {state}.")
        except Exception as exc:
            self.status_label.setText("Error")
            self.connection_led.set_color("#cc3333")
            self.connection_status_label.setText("Connection error")
            QMessageBox.critical(self, "Set all failed", str(exc))

    def closeEvent(self, event):
        close_fn = getattr(self.controller, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
        super().closeEvent(event)


def main():
    address = "rfc2217://10.200.2.145:2217"
    app = QApplication(sys.argv)
    controller = RealSwitchBoxController(address=address, instrument_name="bbox")
    window = MainWindow(controller, connection_label=f"DC switch box B @ {address}")
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()