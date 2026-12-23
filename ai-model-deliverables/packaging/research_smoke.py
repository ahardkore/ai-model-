"""Run with the INSTALLED interpreter to exercise real scanned PDF and JS actions."""
import io
import threading
from http.server import BaseHTTPRequestHandler,HTTPServer
from PIL import Image,ImageDraw,ImageFont
from web_documents import extract
from browser_access import automate

image=Image.new('RGB',(1200,400),'white')
ImageDraw.Draw(image).text((40,80),'Scanned invoice total 123 dollars',font=ImageFont.load_default(size=46),fill='black')
buffer=io.BytesIO();image.save(buffer,format='PDF')
result=extract(buffer.getvalue(),'pdf')
assert '123' in result['text'],result
assert result['pages'][0]['method']=='ocr',result

class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers()
        self.wfile.write(b'''<!doctype html><input id="value"><button>Apply</button><p>Ready</p>
<script>document.querySelector('button').onclick=()=>{document.querySelector('p').textContent=document.querySelector('input').value;};</script>''')

server=HTTPServer(('127.0.0.1',0),Page)
threading.Thread(target=server.serve_forever,daemon=True).start()
try:
    result=automate('http://127.0.0.1:'+str(server.server_port),[
        dict(type='fill',selector='#value',text='Installed browser works'),
        dict(type='click',selector='button'),dict(type='assert_text',text='Installed browser works')],local=True)
    assert len(result['steps'])==3,result
finally:server.shutdown();server.server_close()
print('Installed scanned-PDF OCR and Chromium JavaScript actions passed.')
