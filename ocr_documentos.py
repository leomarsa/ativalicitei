"""Reconhecimento local de páginas digitalizadas, reutilizável em consultas de documentos."""


class OCRDocumento:
    """Mantém o PDF renderizável e compartilha o motor entre os anexos da consulta."""

    def __init__(self, motor=None):
        self.motor = motor

    def reconhecer(self, documento, indice):
        if self.motor is None:
            try:
                from rapidocr import RapidOCR
                import onnxruntime  # Verifica a presença do motor antes de carregar os modelos.
            except ImportError as exc:
                raise RuntimeError("OCR indisponível nesta instalação. Atualize o AtivaLICITEI com um "
                                   "instalador que inclua o RapidOCR e o ONNX Runtime.") from exc
            self.motor = RapidOCR()
        pagina = documento[indice]
        try:
            bitmap = pagina.render(scale=3)
            try:
                resultado = self.motor(bitmap.to_pil().convert("RGB"))
                return " ".join(resultado.txts or ())
            finally:
                bitmap.close()
        finally:
            pagina.close()
