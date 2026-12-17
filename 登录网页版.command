#!/bin/zsh
cd "$(dirname "$0")"
/usr/bin/python3 tools/start_webcloud.py --account self --headed
