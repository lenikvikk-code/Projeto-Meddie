"""Modo de voz local. A animação acompanha eventos, sem câmera e sem inferência."""
from __future__ import annotations

import math
import random
import time
import tkinter as tk

BG = "#0C1018"
PANEL = "#1B2230"
INK = "#E8EAF0"
MUTED = "#A5AEC0"
RUBY = "#FF405F"
QUALITY = {"baixa": (20, 5), "normal": (24, 7), "alta": (30, 10)}

# Coordenadas normalizadas da borda externa até o canto interno do olho.
def _lid(t, opening, upper):
    arch = 4 * t * (1 - t)
    base = -.058 + .139 * t + .047 * arch
    return base + arch * opening * ((-.218 + .053 * t) if upper else (.077 + .025 * t))


def _mix(a, b, amount):
    return tuple(round(x + amount * (y - x)) for x, y in zip(a, b))


def _iris_image(radius, canvas):
    """Textura calculada apenas no modo voz, compartilhada pelos dois olhos."""
    try:
        from PIL import Image, ImageDraw, ImageTk
    except ImportError:
        return None
    radius = max(4, round(radius))
    r = 2 * radius
    out = Image.new("RGBA", (r * 2, r * 2))
    brush = ImageDraw.Draw(out)
    rng = random.Random(310)
    for i in range(r, 0, -1):
        f = i / r
        outer = (30, 11, 29)
        red = (213, 12, 48)
        if f > .85:
            color = _mix(red, outer, (f - .85) / .15)
        else:
            color = _mix((63, 3, 29), red, f / .85)
        brush.ellipse((r-i, r-i, r+i, r+i), fill=color)

    def pos(angle, distance):
        return (r + math.cos(angle) * r * distance, r + math.sin(angle) * r * distance)

    for _ in range(360):
        a = rng.random() * math.tau
        f = rng.uniform(.48, .75)
        glow = max(0, math.sin(a)) * rng.uniform(.1, .85)
        shade = _mix(rng.choice(((123, 8, 40), (70, 3, 25), (180, 13, 39))), (255, 98, 88), glow)
        brush.line([pos(a, f), pos(a + rng.uniform(-.05, .05), rng.uniform(.74, .91))],
                   fill=shade, width=max(1, r // 80))
    for fraction, color, weight in ((.95, "#31132B", .03), (.89, "#FF3458", .009),
                                    (.52, "#8D0A32", .042), (.45, "#EF2347", .018)):
        dist = r * fraction
        brush.ellipse((r-dist, r-dist, r+dist, r+dist), outline=color, width=max(1, int(r*weight)))
    for d, start, end, color in ((.82, 34, 133, "#FF6767"), (.78, 80, 111, "#FF9985"),
                                 (.62, 127, 151, "#FF4863"), (.85, 157, 173, "#FFA2AB")):
        dist = r * d
        brush.arc((r-dist, r-dist, r+dist, r+dist), start, end, fill=color, width=max(1, int(.018*r)))
    for distance, color in ((.434, "#170D1A"), (.388, "#080C15")):
        dist = r * distance
        brush.ellipse((r-dist, r-dist, r+dist, r+dist), fill=color)
    for dx, dy, size, color in ((-.33, -.31, .134, "#FFF0EC"), (-.15, -.43, .055, "#FFFDF9"),
                                (.27, .34, .045, "#FF98A2"), (.53, .16, .032, "#FFECED")):
        x, y, s = r + dx*r, r + dy*r, size*r
        brush.ellipse((x-s, y-s, x+s, y+s), fill=color)
    return ImageTk.PhotoImage(out.resize((radius*2, radius*2), Image.Resampling.LANCZOS), master=canvas)


class _Eye:
    """A íris é móvel. As máscaras da pálpebra são atualizadas apenas ao piscar ou expressar."""
    def __init__(self, canvas, edge, cy, width, sign, texture):
        self.canvas = canvas
        self.edge, self.cy, self.width, self.sign = edge, cy, width, sign
        self.opening = None
        self._gaze = (0.0, 0.0)
        self.tag = "esquerdo" if sign > 0 else "direito"
        self.x = edge + sign * width * .535
        self.y = cy + width * .032
        radius = width * .195
        # Esclera em degradê, com bordas cobertas pelas máscaras.
        for i in range(96):
            x0, y0 = self._point(-.008, -.25 + i * .00475)
            x1, y1 = self._point(1.008, -.25 + (i+1) * .00475)
            color = _mix((43, 51, 72), (205, 217, 233), min(1, i / 68))
            canvas.create_rectangle(x0, y0, x1, y1+2, fill="#%02x%02x%02x" % color, outline="")
        if texture is not None:
            canvas.create_image(self.x, self.y, image=texture, tags=self.tag)
        else:
            for size, shade in ((1, "#471029"), (.95, "#BD133A"), (.78, "#F72047"),
                                (.66, "#C00C3F"), (.46, "#070C16")):
                d = size * radius
                canvas.create_oval(self.x-d, self.y-d, self.x+d, self.y+d, fill=shade,
                                   outline="", tags=self.tag)
            x, y, d = self.x - radius*.32, self.y - radius*.27, radius*.125
            canvas.create_oval(x-d, y-d, x+d, y+d, fill="#FFF6F1", outline="", tags=self.tag)

        self.top = self._polygon(BG)
        self.bottom = self._polygon(BG)
        self.crease = self._polygon("#313B51")
        self.liner = self._polygon("#070911")
        self.rim = self._polygon("#74859F")
        self.lower = self._polygon("#64738E")
        self.accent = self._polygon("#BC1D44")
        self.brow = self._polygon("#596782")
        self.brow_light = self._polygon("#8594AB")
        self.lashes = [self._polygon("#8F9CB3" if i < 3 else "#616F88") for i in range(7)]
        self.draw(0.0, 0.0, 0.0)

    def _point(self, x, y):
        return self.edge + self.sign * x * self.width, self.cy + y * self.width

    def _polygon(self, color):
        return self.canvas.create_polygon(0, 0, 0, 0, 0, 0, fill=color, outline="")

    def _shape(self, item, points):
        self.canvas.coords(item, *[n for pair in points for n in self._point(*pair)])

    def draw(self, opening, dx, dy):
        x, y = round(dx * self.width), round(dy * self.width)
        if self._gaze != (x, y):
            self.canvas.move(self.tag, x-self._gaze[0], y-self._gaze[1])
            self._gaze = x, y
        opening = round(opening, 2)
        if self.opening == opening:
            return
        self.opening = opening
        steps = [i / 38 for i in range(39)]
        upper = [(t, _lid(t, opening, True)) for t in steps]
        lower = [(t, _lid(t, opening, False)) for t in steps]
        self._shape(self.top, [(-.04, -.36), (-.04, upper[0][1]), *upper,
                               (1.04, upper[-1][1]), (1.04, -.36)])
        self._shape(self.bottom, [(-.04, .36), (-.04, lower[0][1]), *lower,
                                  (1.04, lower[-1][1]), (1.04, .36)])
        # Cada traço usa espessura variável, com cauda afilada nos cantos.
        arch = [(t, y - .053 * (1-t) ** .8 - .003) for t, y in upper]
        self._shape(self.liner, [(-.12, -.135), *arch, *reversed(upper)])
        self._shape(self.rim, [(-.13, -.144), *arch,
                              *[(t, y - .014*(1-t)) for t, y in reversed(arch)]])
        self._shape(self.lower, [*lower, *[(t, y+.008*math.sin(t*math.pi))
                                          for t, y in reversed(lower)]])
        self._shape(self.accent, [(-.12, -.135), *upper[:14],
                                   *[(t, y+.006*(1-t)) for t, y in reversed(upper[:14])]])
        crease = [(t, y - .066*math.sin(t*math.pi)) for t, y in arch[2:-2]]
        self._shape(self.crease, [*crease, *[(t, y-.009*math.sin(t*math.pi))
                                              for t, y in reversed(crease)]])
        for i, lash in enumerate(self.lashes):
            t = i * .042
            y = _lid(t, opening, True) - .055 * (1-t)**.8
            length = .124 * (1-i/10)
            edge = [(t - length * f, y - length * (.04*f + .49*f*f)) for f in
                    (0, .16, .34, .51, .68, .85, 1)]
            self._shape(lash, [*edge, *[(x + .014*(1-j/6), z - .016*(1-j/6))
                                          for j, (x,z) in reversed(list(enumerate(edge)))]])
        brow = [(t, -.335 - .045*(opening-.85) + .42*(t-.43)**2) for t in steps[1:-4]]
        self._shape(self.brow, [*brow, *[(t, y-.036*math.sin(t*3.3))
                                         for t, y in reversed(brow)]])
        self._shape(self.brow_light, [*brow[:20], *[(t, y-.005) for t, y in reversed(brow[:20])]])


# Estado visual e abertura das pálpebras em relação ao olhar normal.
EXPRESSIONS = {
    "iniciando": ("Preparando a voz", .78),
    "repouso": ("Em repouso", .76),
    "ouvindo": ("Ouvindo", 1.04),
    "escutando": ("Ouvindo", 1.04),
    "captando": ("Escutando você", 1.08),
    "pausado": ("Escuta pausada", .60),
    "transcrevendo": ("Transcrevendo", .87),
    "processando": ("Pensando", .86),
    "respondendo": ("Respondendo", .94),
    "falando": ("Falando", .96),
    "erro": ("Voz indisponível", .65),
}


class VoiceView(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=BG)
        self.app = app
        self.active = False
        self._closing = False
        self._job = None
        self.fps = 0.0
        self._eyes = []
        self._texture = None
        self._size = None
        self._state = "repouso"
        self._muted = False
        self._last_pointer = None
        self._moved = 0
        self._blink = 0
        self._opened = 0
        self._t = 0
        self._x = self._y = 0
        self._openness = .85
        self._transcript = ""
        self._last_width = 0
        self.set_quality(getattr(app.cfg, "animation_quality", "normal"))
        self._controls()
        self.canvas.bind("<Map>", self._resume)
        self.canvas.bind("<Unmap>", self._pause)
        self.canvas.bind("<Configure>", self._resize)
        self.bind("<Destroy>", self._pause)

    def _controls(self):
        app = self.app
        px = app.px
        def button(parent, label, action, color=INK, background=PANEL):
            return tk.Button(parent, text=label, command=action, fg=color, bg=background,
                             font=app.font(-1), activebackground="#394359", activeforeground=INK,
                             relief="flat", bd=0, highlightthickness=0, padx=px(12),
                             pady=px(8), cursor="hand2", disabledforeground="#798297")

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=px(12), pady=(px(12), 0))
        button(bar, "‹  Voltar ao chat", app._toggle_voice, INK, BG).pack(side="left")
        button(bar, "Encerrar", app._on_close, MUTED, BG).pack(side="right")
        self.transcript_btn = button(bar, "Transcrição", self._toggle_transcript, MUTED, BG)
        self.transcript_btn.pack(side="right")
        self.actions = tk.Frame(self, bg=BG)
        self.actions.pack(side="bottom", pady=(px(11), px(26)))
        self.mic_btn = button(self.actions, "Silenciar", app._mute_voice, INK, PANEL)
        self.mic_btn.pack(side="left", padx=px(3))
        self.finish_btn = button(self.actions, "Concluir fala", app._finish_voice, "white", "#B00D34")
        self.finish_btn.pack(side="left", padx=px(3))
        self.stop_btn = button(self.actions, "Interromper", app._stop, INK)
        self.stop_btn.pack(side="left", padx=px(3))
        self.status = tk.Label(self, bg=BG, fg=INK, font=app.font(0, "bold"), justify="center")
        self.status.pack(side="bottom", fill="x")
        self.caption = tk.Text(self, height=3, width=1, wrap="word", state="disabled", bd=0,
                               highlightthickness=0, bg=BG, fg=MUTED, font=app.font(-1),
                               selectbackground="#821A33", selectforeground="white", padx=px(6))
        self.canvas = tk.Canvas(self, width=1, height=1, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.set_state("repouso")

    def _toggle_transcript(self):
        if self.caption.winfo_manager():
            self.caption.pack_forget()
            self.transcript_btn.configure(text="Transcrição")
        else:
            self.caption.pack(side="bottom", fill="x", before=self.canvas, pady=8,
                              padx=self.app.px(20))
            self.transcript_btn.configure(text="Ocultar texto")
            self.set_transcript(self._transcript)

    def set_transcript(self, text):
        self._transcript = text
        if self.caption.winfo_manager():
            self.caption.configure(state="normal")
            self.caption.delete("1.0", "end")
            self.caption.insert("1.0", text)
            self.caption.configure(state="disabled")
            self.caption.see("end")

    def set_muted(self, muted):
        self._muted = muted
        self.mic_btn.configure(text="Ativar microfone" if muted else "Silenciar")
        self.set_state(self._state)

    def set_state(self, state):
        self._state = state.casefold()
        label = EXPRESSIONS.get(self._state, (state.capitalize(), .8))[0]
        listening = not self._muted and self._state in ("ouvindo", "escutando", "captando")
        if self._muted and self._state not in ("processando", "falando", "respondendo", "erro"):
            label = "Microfone desativado"
        elif listening:
            label = "●  " + label + "   ·   Microfone ativo"
        self.status.configure(text=label, fg=RUBY if listening or self._state == "erro" else INK)
        recording = listening and self._state == "captando"
        self.finish_btn.configure(state="normal" if recording else "disabled",
                                  bg="#B00D34" if recording else PANEL)
        self.stop_btn.configure(state="normal" if self._state in ("captando", "transcrevendo", "processando",
                                                                  "falando", "respondendo") else "disabled")
        self._moved = time.monotonic()

    @property
    def microphone(self):
        if not self.active:
            return "Desligado"
        if self._muted:
            return "Silenciado"
        return {"iniciando": "Iniciando", "ouvindo": "Ouvindo", "escutando": "Ouvindo",
                "captando": "Captando", "erro": "Indisponível"}.get(self._state, "Pausado")

    def set_quality(self, quality):
        self._fps, self._idle_fps = QUALITY.get(quality, QUALITY["normal"])

    def show(self):
        self.app.preferences.place_forget()
        self._opened = self._t = time.monotonic()
        self._blink = self._opened + random.uniform(2.7, 5.8)
        self.active = True
        self._closing = False
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()
        self.focus_set()
        self._resume()

    def hide(self):
        self.active = False
        self._closing = True
        self._close_time = time.monotonic()
        if self.caption.winfo_manager():
            self._toggle_transcript()
        self._transcript = ""
        self.caption.configure(state="normal")
        self.caption.delete("1.0", "end")
        self.caption.configure(state="disabled")
        if not self.winfo_viewable():
            self._finish_hide()
        else:
            self._pause()
            self._resume()

    def _finish_hide(self):
        self._closing = False
        self._pause()
        self.place_forget()
        self.canvas.delete("all")
        self._eyes.clear()
        self._size = self._texture = None
        self.app.entry.focus_set()

    def _pause(self, _event=None):
        self.fps = 0.0
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _resume(self, _event=None):
        if (self.active or self._closing) and self._job is None and self.canvas.winfo_viewable():
            self._fps_start = time.monotonic()
            self._frame_count = 0
            self._job = self.after_idle(self._frame)

    def _resize(self, _event):
        self._resize_at = time.monotonic() + .08 if self._eyes else 0
        self._resume()

    def _redraw_assets(self, w, h):
        self.canvas.delete("all")
        width = min(w * .36, h * .96)
        cy = h * .54
        radius = round(width * .195)
        if self._texture is None or self._last_width != radius:
            self._texture = _iris_image(radius, self.canvas)
            self._last_width = radius
        self._eyes = [_Eye(self.canvas, w * .5 - side * width * 1.20, cy, width, side, self._texture)
                      for side in (1, -1)]
        self._size = (w, h)

    def _frame(self):
        self._job = None
        if not (self.active or self._closing) or not self.canvas.winfo_viewable():
            return
        now = time.monotonic()
        if self._closing and now - self._close_time >= .19:
            self._finish_hide()
            return
        elapsed = now - self._fps_start
        if elapsed >= 1:
            self.fps = self._frame_count / elapsed
            self._fps_start, self._frame_count = now, 0
        self._frame_count += 1
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if (w, h) != self._size and now >= getattr(self, "_resize_at", 0):
            self._redraw_assets(w, h)
        pointer = self.canvas.winfo_pointerxy()
        if pointer != self._last_pointer:
            self._last_pointer = pointer
            self._moved = now
        # Transição gradual de volta ao centro depois de dois segundos sem movimento.
        attention = min(1.0, max(0.0, 3.0 - (now - self._moved)))
        px = (pointer[0] - self.canvas.winfo_rootx()) / max(1, w) - .5
        py = (pointer[1] - self.canvas.winfo_rooty()) / max(1, h) - .5
        x = math.tanh(px * 3) * .079 * attention
        y = math.tanh(py * 3) * .040 * attention
        if self._state in ("processando", "transcrevendo"):
            x, y = -.051, -.025
        elif self._state in ("falando", "respondendo", "captando"):
            x *= .18
            y *= .18
        elif self._state == "erro":
            x, y = 0, .028
        if self._state != "captando":
            x += .005 * math.sin(now * 1.8)
            y += .003 * math.sin(now * 2.9)
        a = 1.0 - math.exp(-13 * max(0.0, now - self._t))
        self._x += a * (x - self._x)
        self._y += a * (y - self._y)
        target = EXPRESSIONS.get(self._state, ("", .85))[1]
        self._openness += a * (target - self._openness)
        self._t = now
        if now > self._blink + .22:
            self._blink = now + random.uniform(2.9, 6.4)
        blink = max(0, min(1, (now-self._blink) / .22))
        fraction = 1.0 - math.sin(blink * math.pi) ** 2
        fraction *= min(1, (now - self._opened) / .43)
        if self._closing:
            fraction *= max(0.0, 1 - (now - self._close_time)/.19)
        for i, eye in enumerate(self._eyes):
            eye.draw(self._openness * fraction * (1 - i*.015), self._x, self._y)
        active = (self._closing or now-self._opened < .6 or now-self._moved < 3.4
                  or self._blink-now < .22 or self._state in ("falando", "captando", "processando",
                                                            "transcrevendo", "respondendo"))
        fps = self._fps if active else self._idle_fps
        self._job = self.after(max(1, math.ceil(1000 * (1/fps - (time.monotonic() - now)))), self._frame)
