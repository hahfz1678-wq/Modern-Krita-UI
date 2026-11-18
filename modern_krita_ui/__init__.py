from krita import Krita
from .modern_krita_ui import ModernKritaUI

instance = Krita.instance()
instance.addExtension(ModernKritaUI(instance))