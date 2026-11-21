import logging

# Durante os testes, mensagens do log do app não vão para o console.
logging.getLogger("pcmonitor").addHandler(logging.NullHandler())
