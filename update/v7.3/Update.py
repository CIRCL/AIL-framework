#!/usr/bin/env python3
import os
import sys

sys.path.append(os.environ['AIL_HOME'])
from update.bin.ail_updater import AIL_Updater


if __name__ == '__main__':
    AIL_Updater('v7.3').run_update()
