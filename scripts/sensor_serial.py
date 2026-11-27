"""Puerto USB nativo de la S3, sin activar las lineas de reinicio del cargador."""
import serial


def open_sensor_port(name, timeout=0.3, write_timeout=2):
    # Definir las senales ANTES de abrir: Serial(name) activa DTR/RTS por defecto.
    # Esto es para Hardware CDC/JTAG de la S3; el puente TinyUSB de la CAM usa
    # otra secuencia y debe seguir utilizando camera_tool.py.
    port = serial.Serial(port=None, baudrate=115200, timeout=timeout, write_timeout=write_timeout)
    port.dtr = False
    port.rts = False
    port.port = name
    port.open()
    return port
