import re
import sys
from abc import ABC, abstractmethod
from functools import wraps
import deepl
import time                      
from deepl.exceptions import ConnectionException
# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------
AUTH_KEY = 'fe3bb170-afb5-0eab-12b4-1476b22a4517:fx'
#AUTH_KEY = '27af2278-bb8a-4e21-9a0e-556ff034f48c:fx'

INFILE   = 'test.yml'
OUTFILE  = 'output_2.yml'
SRC_LANG = 'ES'
TGT_LANG = 'IT'
DEBUG    = False  # If True: only pre-translation & XML wrap, with debug prints
# -----------------------------------------------------------------------------
# Project-specific Pre- and Post- translation rules
# (Inlined from traduzione.py)
# -----------------------------------------------------------------------------

def replace_le_el(t: str) -> str:
    return t.replace('|El','|E').replace('|Le','|E').replace('|lE','|E')

def sostituisci_ES_ElLa(t: str) -> str:
    return t.replace("Custom('ES_ElLa')", "Custom('IT_NAM_COL3')")

def sostituisci_ES_OA_and_ES_EA(t: str) -> str:
    return t.replace("Custom('ES_OA')","Custom('DE_END_PRO_S_N')").replace("Custom('ES_EA')","Custom('DE_END_PRO_S_N')")

def sostituisci_DelDela(t: str) -> str:
    return t.replace("Custom('ES_DelDela')","Custom('DE_PRO_PER_P_3P_A')")

_RE_UN_PRE = re.compile(
    r"(un)\[(.+?)\.Custom\('ES_XA'\)\]", 
    flags=re.IGNORECASE
)

def un_una_pre_traduzione(text: str) -> str:
    def repl(m: re.Match) -> str:
        prefix = m.group(1)
        inner  = m.group(2)
        return f"{prefix}[{inner}.Custom('DE_PRO_POS_P_2P')]"

    return _RE_UN_PRE.sub(repl, text)

def sostituisci_GetHerHim(t: str) -> str:
    i = t.find('[')
    while i != -1:
        j = t.find(']', i)
        seg = t[i+1:j]
        if 'GetHerHim' in seg:
            if i>0 and t[i-1] != ' ':
                t = t[:i] + 'lo [' + t[i+1:]
                rep = seg.replace('GetHerHim',"Custom('DE_END_PRO_S_N')")
                t = t[:i+4] + rep + t[j+3:]
                j = i+4+len(rep)
            else:
                t = t[:i] + t[j+1:]
        i = t.find('[', j)
    return t.strip()

def rimuovi_ES_OnOna(t: str) -> str:
    return re.sub(r"\[[^\]]+\.Custom\('ES_OnOna'\)\]", '', t)

def rimuovi_ES_AlAla(t: str) -> str:
    pattern = r"\[[^\]]*Custom\('ES_AlAla'\)[^\]]*\]"
    return re.sub(pattern, '', t, flags=re.IGNORECASE)

def titolo_inizio_testo(t: str, opts) -> str:
    if t.startswith('['):
        e = t.find(']')
        if e>0:
            content = t[1:e]
            for op in opts:
                if op in content:
                    pre = content.split(op)[0].strip()
                    t = t.replace(f"[{content}]", f"[{pre}Custom('IT_NAM_COL3')][{content}]", 1)
                    break
    return t


_RE_REMOVE_TITLE_AFTER_POS = re.compile(
    r"(\[.*?Custom\('DE_PRO_POS_P_2P'\)\])(\s*)\[[^\]]*Custom\('IT_NAM_COL3'\)\]"
)

def remove_pos_then_title(text: str) -> str:
    return _RE_REMOVE_TITLE_AFTER_POS.sub(r"\1\2", text)

# Post-translation rules

def controllo_di_prima_di_IT_NAM_COL2(text: str) -> str:
    return re.sub(r"\bdi\b\s*\[(.*?\.Custom\('IT_NAM_COL2'\))\]", r"[\1]", text)

def insert_IT_NAM_COL3(text: str, opts) -> str:
    idx = 1
    while '[' in text[idx:]:
        start = text.find('[', idx)
        end = text.find(']', start)
        if start<0 or end<0: break
        if text[start-1] == ']':
            idx = end+1
            continue
        content = text[start+1:end]
        for op in opts:
            if op in content:
                key = content.split(op)[0].strip()
                before = text[start-3:start]
                tag = 'IT_NAM_COL2' if before == 'di ' else 'IT_NAM_COL3'
                repl = f"[{key}Custom('{tag}')][{content}]"
                text = text[:start] + repl + text[end+1:]
                idx = start + len(repl)
                break
        else:
            idx = end+1
    return controllo_di_prima_di_IT_NAM_COL2(text)




from functools import lru_cache

_translator_singleton: "deepl.Translator|None" = None

def _get_translator() -> "deepl.Translator":
    global _translator_singleton
    if _translator_singleton is None:
        import deepl
        _translator_singleton = deepl.Translator(AUTH_KEY)
    return _translator_singleton

@lru_cache(maxsize=4096)
def _to_it(text: str, /, src: str = SRC_LANG, tgt: str = TGT_LANG) -> str:
    """Traduci segmento *una sola volta* e riusa il risultato."""
    return _get_translator().translate_text(
        text,
        source_lang=src,
        target_lang=tgt,
        formality="less",
    ).text

_RE_SEL_ISF = re.compile(r"""
    \[
    \s*Select_CString          # tag
    \s*\(                      # eventuali spazi dopo (
    \s*(?P<expr>[^,]+?\.IsFemale)
    \s*,\s*'(?P<fem>[^']+)'
    \s*,\s*'(?P<masc>[^']+)'
    \s*\)                      # ← adesso accetta spazi prima di )
    \s*\]
""", re.VERBOSE)

# 2️⃣  (opz.) proteggi gli apostrofi nelle traduzioni
def _quote(txt: str) -> str:
    return txt.replace("'", r"’")

def estrai_e_traduci_isfemale(text: str) -> str:
    def repl(m: re.Match) -> str:
        expr, fem_es, masc_es = m.group("expr", "fem", "masc")
        fem_it  = _quote(_to_it(fem_es))
        masc_it = _quote(_to_it(masc_es))
        return f"[Select_CString({expr}, '{fem_it}', '{masc_it}')]"
    return _RE_SEL_ISF.sub(repl, text)

def check_rimuovi_spazi_tra_quadre(t: str) -> str:
    # placeholder for future logic
    return t

def rimuovi_spazi_un_una_post_traduzione(t: str) -> str:
    return re.sub(r"un\s*\[\s*(.+?)\s*\.Custom\('DE_PRO_POS_P_2P'\)\s*\]", r"un[\1.Custom('DE_PRO_POS_P_2P')]", t, flags=re.IGNORECASE)

_RE_TORE_TRICE2 = re.compile(
    r"(\b\w+\b)\s*\[(?P<var>\w+)\.Custom\('ES_XA'\)\]",
    flags=re.IGNORECASE
)

def tore_trice(text: str) -> str:
    def _repl(m: re.Match) -> str:
        w   = m.group(1)          # es. "attore"
        var = m.group('var')      # es. "attore" o "nomad"
        # se finisce in "tore" → genero "trice", altrimenti lascio w
        fem = (w[:-4] + 'trice') if w.lower().endswith('tore') else w
        # ricostruisco il Select_CString
        return f"[Select_CString({var}.IsFemale,'{fem}','{w}')]"

    return _RE_TORE_TRICE2.sub(_repl, text)

_RE_INVERTED_EMP = re.compile(
    r"#!\s*#EMP",          # ordine sbagliato
    flags=re.MULTILINE
)

def drop_inverted_emp(text: str) -> str:
    """
    • "#EMP … #!"   -> resta com'è (ordine corretto)
    • "#! … #EMP"   -> rimosso
    Funziona anche se le coppie corrette/invertite sono ripetute:
        '#EMP #! #! #EMP'  -> '#EMP #!'
    """
    return _RE_INVERTED_EMP.sub('', text)

_RE_ATTACH_OR_DROP_END_PRO = re.compile(r"""
    \b
    (?P<word>\w+)          # parola appena prima della quadra
    \s*                    # eventuali spazi
    \[
        (?P<tag>[^]]*?Custom\('DE_END_PRO_S_N'\)[^]]*?)
    \]
""", flags=re.VERBOSE | re.IGNORECASE)


def attach_or_drop_DE_END_PRO_S_N(text: str) -> str:
    def _repl(m: re.Match) -> str:
        word = m.group('word')
        tag  = m.group('tag')
        last = word[-1].lower()

        if last in {'a', 'o'}:
            # sostituisci l’ultima lettera con la quadra
            return f"{word[:-1]}[{tag}]"
        else:
            # parola lasciata intatta, placeholder rimosso
            return word

    return _RE_ATTACH_OR_DROP_END_PRO.sub(_repl, text)


_RE_POSSESSIVE_CUSTOM2 = re.compile(
    r"(?P<art>il|la)\s+"
    r"(?P<poss>mio|mia|suo|sua)\s*"
    r"(?P<code>\[ROOT\.Char\.Custom2\(\s*[^,]+,\s*(?P<var>\w+)\s*\)\])",
    flags=re.IGNORECASE
)

def replace_possessive_custom2(text: str) -> str:
    def repl(m: re.Match) -> str:
        art = m.group("art")
        poss = m.group("poss")
        code = m.group("code")
        var = m.group("var")
        # pronome base: 'mi' per mio/mia, 'su' per suo/sua
        pron = "mi" if poss.lower().startswith("mi") else "su"
        # se il possessivo originale era maiuscolo (es. 'Mia'), capitalizza il pronome
        if poss[0].isupper():
            pron = pron.capitalize()
        # |U solo se l’articolo è maiuscolo (Il/La)
        uflag = "|U" if art[0].isupper() else ""
        artTag = f"[{var}.Custom('DE_ART_DEF_P_A'){uflag}]"
        pronTag = f"{pron}[{var}.Custom('DE_END_PRO_S_N')]"
        return f"{artTag} {pronTag} {code}"

    return _RE_POSSESSIVE_CUSTOM2.sub(repl, text)

_RE_FIX_END = re.compile(r'"\."\s*$')

def fix_end_row(line: str) -> str:
    return _RE_FIX_END.sub('.""', line)


_RE_POSSESSIVE_CUSTOM2_SCOPE = re.compile(r"""
    (?P<art>il|la|del|della)       # articolo da intercettare
    \s+
    (?P<poss>mio|mia|suo|sua)\s*    # possessivo
    (?P<code>                       # il blocco Custom2(...)
        \[ROOT\.Char\.Custom2\(
            \s*[^,]+,\s*
            (?:SCOPE\.sC\(')?       # opzionale
            (?P<var>\w+)
            '?\)?\s*
        \)\]
    )
""", flags=re.IGNORECASE | re.VERBOSE)

_RE_POSSESSIVE_SEL_SCOPE = re.compile(r"""
    (?P<art>il|la|del|della)    # ① articolo
    \s+
    (?P<poss>mio|mia|suo|sua)\s* # ② possessivo
    (?P<code>                    # ③ blocco Select_CString(...)
      \[
        \s*Select_CString\(\s*
          (?P<var>\w+)\.IsFemale  #    var (es. nomad)
          \s*,\s*'(?P<fem>[^']+)'  #    etichetta femminile
          \s*,\s*'(?P<masc>[^']+)' #    etichetta maschile
        \)\s*
      \]
    )
""", flags=re.IGNORECASE | re.VERBOSE)


def replace_possessive_custom2_scope(text: str,re_poss) -> str:
    def _repl(m: re.Match) -> str:
        art, poss, code, var = m.group('art','poss','code','var')
        # pronome mi/su
        pron = "mi" if poss.lower().startswith("mi") else "su"
        if poss[0].isupper(): pron = pron.capitalize()

        # scelgo il tag per l’articolo
        if art.lower() in ('del','della'):
            art_tag = f"[{var}.Custom('DE_PRO_PER_P_3P_A')]"
        else:
            uflag   = "|U" if art[0].isupper() else ""
            art_tag = f"[{var}.Custom('DE_ART_DEF_P_A'){uflag}]"

        pron_tag = f"{pron}[{var}.Custom('DE_END_PRO_S_N')]"
        return f"{art_tag} {pron_tag} {code}"

    return re_poss.sub(_repl, text)

_RE_DROP_ITNAM_AFTER_DEPRO = re.compile(r"""
    (?P<keep>                                  # ① blocco da conservare
        \[                                     #   apertura [
            (?P<prefix>[^\]]+?)                #   TaskContract.GetEmployer ...
            \.Custom\('DE_PRO_PER_P_3P_A'\)    #   .Custom(...)
            [^\]]*                             #   eventuali |U, spazi, ecc.
        \]                                     #   chiusura ]
    )
    \s*                                        # ② spazi opzionali (anche zero)
    \[                                         # ③ blocco da cancellare
        (?P=prefix)\.Custom\('IT_NAM_COL3'\)    #   stesso prefisso + IT_NAM_COL3
        [^\]]*                                 #   eventuali |U
    \]                                         #   chiusura ]
""", re.VERBOSE)



def drop_itnam_after_depro(text: str) -> str:
    """
    Esempio:
        [X.Custom('DE_PRO_PER_P_3P_A')] [X.Custom('IT_NAM_COL3')][X.GetName]
    diventa:
        [X.Custom('DE_PRO_PER_P_3P_A')] [X.GetName]
    """
    return _RE_DROP_ITNAM_AFTER_DEPRO.sub(r"\g<keep>", text)


_RE_COLLAPSE_NAM = re.compile(r"""
    \[                                  # 1) primo [
      (?P<prefix>                       #   catturo il corpo “prefix” senza |U
         [^\]]+Custom\('IT_NAM_COL[23]'\)
      )
      (?P<flag1>\|U)?                   #   eventuale “|U”
    \]
    \s*                                 #  spazi
    \[                                  # 2) secondo [
      (?P=prefix)                       #   stesso prefix
      (?:\|U)?                          #   ma ignoro |U (se c’è o no)
    \]
    \s*                                 #  spazi
    \[                                  # 3) terzo [
      (?P<inner>[^\]]+\|l)              #   tutto ciò che finisce con “|l”
    \]
""", flags=re.VERBOSE)


_RE_CONCEPT_STRIP = re.compile(
    r"""
    \[Concept\(           # “[Concept(
      \s*'[^']+'          #   primo arg: 'qualcosa'
      \s*,\s*'(?P<target>[^']+)'  #   secondo arg in '…', lo catturo
      \s*\)\|E\]          # )|E]
    """,
    flags=re.VERBOSE
)


# -----------------------------------------------------------------------------
# Helpers & Patterns
# -----------------------------------------------------------------------------
_RE_NL = re.compile(r"(\\n)")

_RE_LINE      = re.compile(r'^(?P<k>[^:]+):\s*"(?P<v>.*?)"')
_RE_VAR       = re.compile(r"(\$\w+\$)")
_RE_CODE      = re.compile(r"(\[[^\]]+\])")

_RE_HASH_FULL = re.compile(r"""
    (                        # gruppo 1: apertura
      \#p;bold               #   caso specifico “#p;bold”
     | \#\w+\b               #   oppure “#” + parola
    )                        # fine gruppo 1
    (.*?)                    # gruppo 2: tutto quello che sta in mezzo
    (\#!)                    # gruppo 3: il marker di chiusura “#!”
    """, flags=re.VERBOSE)


_RE_REMOVE_DUPLICATE = re.compile(r"(\[[^\]]+\])\s+\1")
_RE_REMOVE_DUPLICATE_ITNAM = re.compile(
    r"(\[[^\]]+Custom\('IT_NAM_COL3'\)\|U\])\s*\[[^\]]+Custom\('IT_NAM_COL3'\)\]"
)
def is_code_only(text: str) -> bool:
    t = _RE_VAR.sub('', text)
    t = _RE_CODE.sub('', t)
    t = re.sub(r"#\w+\b|#!", '', t)
    return not bool(re.search(r'[A-Za-z]', t))




# -----------------------------------------------------------------------------
# Pipeline infrastructure
# -----------------------------------------------------------------------------
class Step(ABC):
    @abstractmethod
    def __call__(self, text: str) -> str: ...
    def __or__(self, other):
        if isinstance(other, Pipeline): return Pipeline([self, *other.steps])
        if isinstance(other, Step):     return Pipeline([self, other])
        return NotImplemented

class Pipeline(Step):
    def __init__(self, steps): self.steps = steps
    def __call__(self, text: str) -> str:
        for s in self.steps: text = s(text)
        return text

class PreTranslation(Step):
    def __init__(self, opts): self.opts = opts
    def __call__(self, text: str) -> str:
        text = replace_le_el(text)
        text = sostituisci_ES_ElLa(text)
        text = sostituisci_ES_OA_and_ES_EA(text)
        text = un_una_pre_traduzione(text)
        text = titolo_inizio_testo(text, self.opts)
        text = rimuovi_ES_OnOna(text)
        text = rimuovi_ES_AlAla(text)
        text = sostituisci_GetHerHim(text)
        text = sostituisci_DelDela(text)
        text = remove_pos_then_title(text)
        text = _RE_REMOVE_DUPLICATE.sub(r"\1", text)
        text = re.sub(r"\|lE\]", "|l]", text)
        text = _RE_REMOVE_DUPLICATE_ITNAM.sub(r"\1", text)
        text = _RE_CONCEPT_STRIP.sub(lambda m: m.group('target'), text)
        
        return text

class XMLWrapper(Step):
    def __call__(self, text: str) -> str:
        text = _RE_NL.sub(r"<ph type='code'>\1</ph>", text)
        # Protect hash-code markers
        text = _RE_HASH_FULL.sub(
            lambda m: f"<ph type='code'>{m.group(1)}</ph>{m.group(2)}<ph type='code'>{m.group(3)}</ph>",
            text
        )
        # Protect $...$
        text = _RE_VAR.sub(r"<ph type='code'>\1</ph>", text)
        # Protect [...]
        text = _RE_CODE.sub(r"<ph type='code'>\1</ph>", text)
        # Collapse adjacent <ph> tags (preserve whitespace)
        text = re.sub(r"</ph>(\s*)<ph type='code'>", r"\1", text)
        return f"<root>{text}</root>"

def ascii_headers(fn):
    @wraps(fn)
    def wrapper(self, xml: str) -> str:
        sess = self.translator._client._session
        sess.headers['User-Agent'] = 'deepl-python/clean'
        sess.headers.pop('X-AppInfo', None)
        return fn(self, xml)
    return wrapper

class DeeplXML(Step):
    MAX_RETRIES = 3               # quante volte riprovare
    BACKOFF     = 2  
    
    def __init__(self, key, src, tgt):
        self.translator = deepl.Translator(key)
        self.src, self.tgt = src, tgt

    @ascii_headers
    def __call__(self, xml: str) -> str:
        context_text = (
            "Traduci in italiano con registro medievale e ambientazione da videogioco di strategia, "
            "pieno di complotti, regni e missioni. Rivolgiti al “tu” in modo informale, "
            "preserva tutti i segnaposto di codice (tag <ph>, Custom, $, #) e mantieni le traduzioni consolidate "
            "per titoli nobiliari e termini di corte."
        )
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                return self.translator.translate_text(
                    xml,
                    context=context_text,
                    source_lang=self.src,
                    target_lang=self.tgt,
                    tag_handling='xml',
                    ignore_tags=['ph'],
                    non_splitting_tags=['root', 'ph'],
                    split_sentences='nonewlines',
                    preserve_formatting=True,
                    formality="less",
                ).text
            except ConnectionException as err:
                if attempt == self.MAX_RETRIES:
                    raise  # fallisce definitivamente
                sleep_s = self.BACKOFF ** (attempt - 1)
                print(f"[WARN] DeepL timeout, retry {attempt}/{self.MAX_RETRIES} fra {sleep_s}s…",
                      file=sys.stderr)
                time.sleep(sleep_s)

class XMLUnwrapper(Step):
    def __call__(self, xml: str) -> str:
        return re.sub(r'</?ph[^>]*>', '', re.sub(r'</?root>', '', xml)).strip()

class PostTranslation(Step):
    def __init__(self, opts): self.opts = opts
    def __call__(self, text: str) -> str:
        text = replace_possessive_custom2(text)
        
        text = estrai_e_traduci_isfemale(text)
        text = check_rimuovi_spazi_tra_quadre(text)
        text = insert_IT_NAM_COL3(text, self.opts)
        text = rimuovi_spazi_un_una_post_traduzione(text)
        text = tore_trice(text) ########da rivedere 
        text = attach_or_drop_DE_END_PRO_S_N(text)
        text = drop_itnam_after_depro(text)
        text = drop_inverted_emp(text)
        text = _RE_REMOVE_DUPLICATE.sub(r"\1", text)
        text = replace_possessive_custom2_scope(text,_RE_POSSESSIVE_CUSTOM2_SCOPE)
        text = replace_possessive_custom2_scope(text,_RE_POSSESSIVE_SEL_SCOPE)
        text = _RE_COLLAPSE_NAM.sub(r"[\g<prefix>\g<flag1>][\g<inner>]", text)
        text = fix_end_row(text)

        return text
    
def _norm(code: str) -> str:
    """
    • converte NBSP (U+00A0) in spazio normale
    • collassa eventuali spazi multipli
    • elimina spazi ai margini
    """
    return re.sub(r'\s+', ' ', code.replace('\u00A0', ' ')).strip()



class FileTranslator:
    def __init__(self, pre: Step, wrap: Step, deepl_step: Step,
                 unwr: Step, post: Step):
        self.pre, self.wrap = pre, wrap
        self.deepl_step = deepl_step
        self.unwr, self.post = unwr, post


    def process(self):
        # 1) carica tutte le righe di input
        with open(INFILE, encoding='utf-8-sig') as f:
            lines = f.readlines()
        total = len(lines)

        # 2) apre subito l’output in scrittura
        with open(OUTFILE, 'w', encoding='utf-8-sig') as fout:
            for idx, line in enumerate(lines, start=1):
                m = _RE_LINE.match(line)
                if m:
                    key, val = m.group('k'), m.group('v')
                    val = val.replace('\n', '\\n')

                    if not is_code_only(val):
                        if DEBUG:
                            pre_txt = self.pre(val)
                            xml_txt = self.wrap(pre_txt)
                            val = xml_txt
                        else:
                            # Pre-processing → wrap
                            pre_txt = self.pre(val)
                            xml_wrapped = self.wrap(pre_txt)

                            # codici prima della traduzione
                            codes_pre = [_norm(c)
                                         for c in re.findall(r"<ph[^>]*>(.*?)</ph>",
                                                             xml_wrapped)]

                            # Traduzione con retry già gestito in DeeplXML
                            xml_translated = self.deepl_step(xml_wrapped)

                            # codici dopo la traduzione
                            codes_post = [_norm(c)
                                          for c in re.findall(r"<ph[^>]*>(.*?)</ph>",
                                                              xml_translated)]

                            if codes_pre != codes_post:
                                print(f"[CODE MISMATCH] {key} (line {idx}):",
                                      file=sys.stderr)
                                print(f"  prima: {codes_pre}", file=sys.stderr)
                                print(f"  dopo : {codes_post}", file=sys.stderr)

                            # unwrap + post-processing
                            val = self.post(self.unwr(xml_translated))

                    # riscrive la riga
                    line = f'{key}: "{val}"\n'

                # 3) scrive subito su disco e flush
                fout.write(line)
                fout.flush()

                # 4) progress bar
                percent = idx / total * 100
                sys.stdout.write(f"\rTranslation progress: {percent:5.1f}%")
                sys.stdout.flush()

        sys.stdout.write("\n")  # a capo finale


# ----------------------------------------------------------------------------
# Execute
# ----------------------------------------------------------------------------
if __name__ == '__main__':
    V_OPTS    = ['GetTitledFirstName','GetFirstNameNoTooltip','GetFirstName','GetTitleAsNameNoTooltip']
    pre        = PreTranslation(V_OPTS)
    wrap       = XMLWrapper()
    deepl_step = DeeplXML(AUTH_KEY, SRC_LANG, TGT_LANG)
    unwr       = XMLUnwrapper()
    post       = PostTranslation(V_OPTS)

    ft = FileTranslator(pre, wrap, deepl_step, unwr, post)
    ft.process()
    print(f'Done: {INFILE} → {OUTFILE} (DEBUG={DEBUG})')


# ["[Concept( 
#IsFemale