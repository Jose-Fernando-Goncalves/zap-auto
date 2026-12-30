import os
import tempfile

# Os testes usam um banco temporário, nunca o banco de verdade.
os.environ["ZAPAUTO_BANCO"] = os.path.join(tempfile.mkdtemp(), "teste.db")
os.environ["ZAPAUTO_MODO_REAL"] = ""
