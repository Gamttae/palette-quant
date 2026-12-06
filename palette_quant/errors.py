"""Error types."""


class PaletteQuantError(Exception):
    """A user-facing problem with an image, palette or argument."""


class PNGError(PaletteQuantError):
    """The input is not a PNG this tool can read."""


class PaletteError(PaletteQuantError):
    """A palette could not be parsed or is unusable."""
