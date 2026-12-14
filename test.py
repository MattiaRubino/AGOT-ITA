from functools import lru_cache, wraps
from typing import List, Optional
from dataclasses import dataclass
import stanza
from stanza.models.common.doc import Document, Word

def ensure_pipeline_loaded(func):
    """Decorator per lazy‐load della pipeline Stanza."""
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        _ = self.pipeline
        return func(self, *args, **kwargs)
    return wrapper

@dataclass
class TokenInfo:
    text: str
    lemma: str
    upos: str
    deprel: str
    feats: Optional[str]
    gender: Optional[str]
    annotate_det: bool
    ao_vowel: str

class ItalianStanzaTokenAnalyzer:
    """
    Analizza ogni parola di un testo italiano con Stanza,
    estraendo POS, dipendenza, genere (se presente),
    e indicando per ogni 'un/una' se va annotato con a/o.
    """
    def __init__(self,
                 processors: str = "tokenize,mwt,pos,lemma,depparse",
                 use_gpu:    bool   = False,
                 device:     str    = "cpu"):
        self.processors = processors
        self.use_gpu    = use_gpu
        self.device     = device

    @property
    @lru_cache(maxsize=1)
    def pipeline(self) -> stanza.Pipeline:
        # Scarica/install se necessario
        try:
            stanza.download("it", processors=self.processors, verbose=False)
        except stanza.resources.common.ResourceNotFoundError:
            pass
        return stanza.Pipeline(
            lang="it",
            processors=self.processors,
            tokenize_pretokenized=False,
            use_gpu=self.use_gpu,
            device=self.device
        )

    @ensure_pipeline_loaded
    def __call__(self, text: str) -> List[TokenInfo]:
        """
        Analizza `text` e restituisce una lista di TokenInfo, ognuno con:
          - text, lemma, upos, deprel, feats, gender
          - annotate_det=True se è 'un/una' determinante di un NOUN marcato
          - ao_vowel = 'o' o 'a' in quel caso, '' altrimenti
        """
        doc: Document = self.pipeline(text)
        tokens: List[TokenInfo] = []

        for sent in doc.sentences:
            for w in sent.words:
                feats = w.feats  # può essere None
                # estrai genere se presente
                gender = None
                if feats:
                    for feat in feats.split("|"):
                        if feat.startswith("Gender="):
                            gender = feat.split("=", 1)[1]

                # decisione su annotate_det / ao_vowel
                annotate_det = False
                ao_vowel     = ""
                if w.upos == "DET" and w.deprel == "det" and w.head > 0:
                    head: Word = sent.words[w.head - 1]
                    # annota solo se testa è NOUN con genere marcato
                    if head.upos == "NOUN" and head.feats and "Gender=" in head.feats:
                        annotate_det = True
                        # 'o' se maschile, 'a' se femminile
                        ao_vowel = "o" if gender and gender.lower().startswith("m") else "a"

                tokens.append(TokenInfo(
                    text=w.text,
                    lemma=w.lemma,
                    upos=w.upos,
                    deprel=w.deprel,
                    feats=feats,
                    gender=gender,
                    annotate_det=annotate_det,
                    ao_vowel=ao_vowel
                ))

        return tokens


# ────────────────  Esempio  ────────────────

if __name__ == "__main__":
    analyzer = ItalianStanzaTokenAnalyzer(use_gpu=False)
    frase = "sceglie la pace con gli altri bambini invece di mettersi alla prova"

    tokens = analyzer(frase)
    # stampa i risultati
    header = (
        f"{'TEXT':>8} | {'UPOS':5} | {'DEP':7} | {'LEMMA':10} | "
        f"{'FEATS':20} | {'GENDER':6} | {'ANNOT?':6} | {'AO'}"
    )
    print(header)
    print("-" * len(header))
    for t in tokens:
        feats  = t.feats  or ""
        gender = t.gender or ""
        ann    = "YES" if t.annotate_det else "NO"
        print(f"{t.text:>8} | {t.upos:5} | {t.deprel:7} | {t.lemma:10} | "
              f"{feats:20} | {gender:6} | {ann:6} | {t.ao_vowel}")
