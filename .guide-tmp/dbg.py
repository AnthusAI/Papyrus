import sys
sys.path.insert(0, 'src')
from papyrus.operator.help_dispatch import answer_help
print(answer_help(['images','generate','--help']))
