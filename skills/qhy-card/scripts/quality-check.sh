#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 1 ]]; then echo "Usage: $0 FILE.html" >&2; exit 2; fi
python3 - "$1" <<'PY'
from html.parser import HTMLParser
from pathlib import Path
import re,sys

text=Path(sys.argv[1]).read_text(encoding='utf-8-sig')
errors=set()
def check_resource(url):
    url=url.strip()
    if url and not url.lower().startswith(('data:', '#')):
        errors.add('non-embedded resource: '+url[:80])

class Card(HTMLParser):
    charset=viewport=False
    in_css=False
    def handle_starttag(self, tag, attrs):
        a={k:(v or '') for k,v in attrs}
        if tag=='meta':
            self.charset |= a.get('charset','').lower()=='utf-8'
            self.viewport |= a.get('name','').lower()=='viewport' and 'width' in a.get('content','')
        if tag=='style': self.in_css=True
        if 'style' in a: self.css(a['style'])
        for key in ('src','poster','xlink:href','href','data'):
            if key=='data' and tag!='object': continue
            if key.endswith('href') and tag in ('a','area'): continue
            if key in a: check_resource(a[key])
        if 'srcset' in a and not a['srcset'].lstrip().startswith('data:'):
            errors.add('inspect srcset for external images')
    def handle_endtag(self,tag):
        if tag=='style': self.in_css=False
    def handle_data(self,data):
        if self.in_css: self.css(data)
    def css(self,css):
        css=re.sub(r'/\*.*?\*/','',css,flags=re.S)
        if re.search(r'@import\b',css,re.I): errors.add('CSS import')
        for url in re.findall(r"""url\(\s*['"]?([^'")]+)""",css,re.I):
            check_resource(url)

card=Card()
card.feed(text)
card.close()
if not card.charset: errors.add('missing UTF-8 meta')
if not card.viewport: errors.add('missing viewport width')
if re.search(r'\{\{[A-Z0-9_]+\}\}',text): errors.add('unfilled template')
if errors: sys.exit('\n'.join('FAIL: '+e for e in sorted(errors)))
print('Static checks passed:',sys.argv[1])
PY
