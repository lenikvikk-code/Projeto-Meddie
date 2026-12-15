from unittest import TestCase

from maddie.speech_text import SentenceBuffer, prepare_speech


class SpeechTextTests(TestCase):
    def test_numbers(self):
        self.assertEqual(prepare_speech("O orçamento aumentou 12,5%, chegando a R$ 15.420,90."),
                         "O orçamento aumentou doze vírgula cinco por cento, chegando a quinze mil quatrocentos e vinte reais e noventa centavos.")
        self.assertEqual(prepare_speech("R$ 1,01"), "um real e um centavo")
        self.assertEqual(prepare_speech("R$ 0,09"), "nove centavos")

    def test_dates_and_units(self):
        self.assertEqual(prepare_speech("02/12/2026, às 14h10, 2 m²."),
                         "dois de dezembro de dois mil e vinte e seis, às quatorze horas e dez minutos, dois metros quadrados.")
        self.assertEqual(prepare_speech("**Dr. João**, DRE, 01:01, 1 kg."),
                         "doutor João, D R E, uma hora e um minuto, um quilo.")

    def test_hidden_and_code(self):
        value = "<think>nunca. nunca!</think>[Aplicação: dados.]Sim. ```py\nprint('Não. ')\n```Depois!"
        b = SentenceBuffer()
        parts = []
        for char in value:
            parts.extend(b.feed(char))
        self.assertEqual(parts + b.finish(), ["Sim.", "Depois!"])
        self.assertEqual(prepare_speech("😄 [Aqui](https://example.org) `print(0)` C:\\tmp\\dado.txt"), "Aqui")
        self.assertEqual(prepare_speech("https://example.org abc@example.com"), "")

    def test_progressive(self):
        b = SentenceBuffer()
        self.assertEqual(b.feed("Dr. José pagou R$ 1."), [])
        self.assertEqual(b.feed("123,90. "), ["Dr. José pagou R$ 1.123,90."])
        self.assertEqual(b.feed("Aguarde... um momento. Mais"), ["Aguarde... um momento."])
        self.assertEqual(b.finish(), ["Mais"])
        self.assertEqual(b.finish(), [])
