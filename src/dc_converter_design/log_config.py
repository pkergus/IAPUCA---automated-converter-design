""" 
Ajoute du mode VERBOSE dans les loggers du module dc_converter_design
"""
import logging
import logging.config  #

# Définir la valeur numérique entre DEBUG (10) et INFO (20)
VERBOSE_LEVEL_NUM = 15
logging.addLevelName(VERBOSE_LEVEL_NUM, "VERBOSE")
logging.VERBOSE = VERBOSE_LEVEL_NUM


def setup_logging():
    def verbose(self, message, *args, **kws):
        #Ajouter la méthode .verbose() dynamiquement
        if self.isEnabledFor(VERBOSE_LEVEL_NUM):
            # Signature correcte de _log en Python 3 :
            # _log(level, msg, args, exc_info=None, extra=None, stack_info=False, stacklevel=1)
            self._log(VERBOSE_LEVEL_NUM, message, args, stacklevel=2, **kws)

    logging.Logger.verbose = verbose
