"""
Adds a VERBOSE logging level (between DEBUG and INFO) and a Logger.verbose method.
"""
import logging
import logging.config

# numerical value between DEBUG (10) and INFO (20)
VERBOSE_LEVEL_NUM = 15
logging.addLevelName(VERBOSE_LEVEL_NUM, "VERBOSE")
logging.VERBOSE = VERBOSE_LEVEL_NUM


def setup_logging():
    def verbose(self, message, *args, **kws):
        if self.isEnabledFor(VERBOSE_LEVEL_NUM):
            self._log(VERBOSE_LEVEL_NUM, message, args, stacklevel=2, **kws)

    logging.Logger.verbose = verbose
