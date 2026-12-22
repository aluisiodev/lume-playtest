"""Spots e-mails and long numbers (phone, document, card). Same rules as LumePrivacy.cs."""
import re
import unicodedata

FEWEST_DIGITS = 8  # shorter numbers are safe codes, tickets and ports from the game
EMAIL = re.compile(r'[^\s@]+(?:@|\s+arroba\s+)[^\s@]+\.[a-z]{2,}', re.I)
NUMBER = re.compile(r'\+?\(?[0-9][0-9 ().,_\-/]*[0-9]')
DASHES = dict.fromkeys(map(ord, '\u2010\u2011\u2012\u2013\u2014\u2015\u2212'), '-')
DATE_OR_ADDRESS = re.compile(r'([0-9]{1,2}[/.\-][0-9]{1,2}[/.\-][0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,3}(\.[0-9]{1,3}){3})')


def normal(text):
    """Typographic dashes, special spaces and wide digits become the plain ones. Call it before mask."""
    return unicodedata.normalize('NFKC', text).translate(DASHES)


def mask(text):
    """Returns the text with personal data replaced. Unchanged text means nothing was found."""
    def number(m):
        personal = sum(c.isdigit() for c in m[0]) >= FEWEST_DIGITS and not DATE_OR_ADDRESS.fullmatch(m[0])
        return '[number]' if personal else m[0]
    return NUMBER.sub(number, EMAIL.sub('[email]', text))
