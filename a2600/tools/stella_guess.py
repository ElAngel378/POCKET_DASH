"""Stella guesses the controller by looking for bytes in the ROM (its ControllerDetector.cxx, usesPaddle, 7.0). Music or
level data can hold a paddle's by accident: then no key starts the game. build_game.py asks here."""
PADDLE = ["a50810", "a50830", "b50830", "243810", "243830", "a53810", "a53830", "b53810", "b53830", "684810", "a5084c", "a43830",
          "b9080030", "b9380030", "b9080010", "24083002", "b5382980d0", "2438850810", "b53849ff0a", "b1f23002e6"]
JOYSTICK = ["243c10", "243c30"]                          # bit INPT4, bpl or bmi


def paddles(rom):
    """[(place, bytes)] of what looks like a paddle game"""
    return [(rom.index(bytes.fromhex(p)), p) for p in PADDLE if bytes.fromhex(p) in rom]


def joystick(rom):
    return any(bytes.fromhex(p) in rom for p in JOYSTICK)
