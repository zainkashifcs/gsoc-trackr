# aboutcode-org/license-expression issue 144: parse() treats the b'' notation as part of the licence key.
# Ends with 0 if the reported behaviour shows, with 1 if bytes parse like the same text.
python - <<'PYTHON'
import sys
from license_expression import ExpressionError, Licensing

licensing = Licensing()
if str(licensing.parse("MIT OR Apache-2.0")) != "MIT OR Apache-2.0":
    print("the text form does not parse, so this would show something else")
    sys.exit(2)
try:
    found = licensing.parse(b"MIT OR Apache-2.0")
except ExpressionError as error:
    print("ExpressionError:", error)
    sys.exit(0 if "b'MIT" in str(error) else 2)
print("bytes parsed as:", found)
sys.exit(1)
PYTHON
