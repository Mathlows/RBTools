"""RB Tools — outils de rangement pour la bibliothèque Rekordbox 6 / 7."""
import warnings

__version__ = "0.1.0"

warnings.filterwarnings("ignore", category=DeprecationWarning, module="sqlalchemy")
warnings.filterwarnings("ignore", message=".*date adapter.*")
