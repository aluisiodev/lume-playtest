"""Spots e-mails and long numbers (phone, document, card). Same rules as LumePrivacy.cs."""
import re

FEWEST_DIGITS = 8  # shorter numbers are safe codes, tickets and ports from the game
EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[a-z]{2,}', re.I)
NUMBER = re.compile(r'\+?\(?[0-9][0-9 ().\-/]*[0-9]')
DATE_OR_ADDRESS = re.compile(r'([0-9]{1,2}[/.\-][0-9]{1,2}[/.\-][0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,3}(\.[0-9]{1,3}){3})')


def mask(text):
    """Returns the text with personal data replaced. Unchanged text means nothing was found."""
    def number(m):
        personal = sum(c.isdigit() for c in m[0]) >= FEWEST_DIGITS and not DATE_OR_ADDRESS.fullmatch(m[0])
        return '[number]' if personal else m[0]
    return NUMBER.sub(number, EMAIL.sub('[email]', text))
