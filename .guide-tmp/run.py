import sys
sys.path.insert(0, 'src')
from papyrus.cli import main
sys.exit(main(sys.argv[1:]))
