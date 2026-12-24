import sys, json, time, os, threading, http.server, functools
sys.path.insert(0, os.getcwd())
from pipeline import render
from playwright.sync_api import sync_playwright
cfg = json.load(open('tools/bench/cfg.json'))
F = [30, 420, 1130]
SW = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
GL = ["--use-gl=angle", "--use-angle=gl", "--ignore-gpu-blocklist"]
def go(name, kw, parts=False):
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(**kw); p = b.new_page(); p.set_default_timeout(120000)
            p.goto(f"http://127.0.0.1:{render._serve()}/index.html"); p.wait_for_function("window.ready"); p.evaluate("c=>init(c)", cfg)
            r = p.evaluate("()=>{const g=_dbg.R.getContext(),e=g.getExtension('WEBGL_debug_renderer_info');return g.getParameter(e?e.UNMASKED_RENDERER_WEBGL:g.RENDERER)}")
            print('##', name, b.version, r, flush=True)
            def t(n, js=''):
                if js: p.evaluate('()=>{' + js + '}')
                p.evaluate('i=>{frame(i)}', F[0]); o = []
                for f in F:
                    a = time.time(); p.evaluate('i=>{frame(i)}', f); o.append(round(time.time() - a, 2))
                print(f'   {n:12s}', o, flush=True)
            t('all')
            if parts:
                t('no reflect', "_dbg.arena.reflect=()=>{}")
                t('no shadow', "_dbg.R.shadowMap.autoUpdate=false")
                t('no bg', "const R=_dbg.R,o=R.render.bind(R);R.render=(s,c)=>{if(R.getRenderTarget()===_dbg.arena.bg)return;o(s,c)}")
                t('no main', "_dbg.R.render=()=>{}")
            b.close()
    except Exception as e: print('##', name, 'FAILED', str(e)[:300], flush=True)
go('shell sw', dict(args=SW), True)
go('new headless sw', dict(args=SW, channel='chromium'))
go('system chrome sw', dict(args=SW, channel='chrome'))
go('new headless llvmpipe', dict(args=GL, channel='chromium', env={**os.environ, 'LIBGL_ALWAYS_SOFTWARE': '1'}))
