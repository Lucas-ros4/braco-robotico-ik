import json
import math
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk, messagebox, filedialog
import serial
import serial.tools.list_ports

# Medidas do braco 
L1 = 4.0           # ombro ate o cotovelo
L2 = 4.0           # cotovelo ate a ponta (nao considerando a garra)
ALTURA_BASE = 5.4  # chao ate o eixo do ombro
ALTURA_MAX = ALTURA_BASE + L1 + L2   

SINAL_OMBRO = 1      # 1: servo > 90 inclina o braço PARA FRENTE
SINAL_COTOVELO = 1   # 1: servo > 90 dobra o antebraço PARA FRENTE

GARRA_ABERTA = 90
GARRA_FECHADA = 0
TOL = 1e-3
PAUSA_ENTRE_PASSOS = 0.2   # segundos
ARQUIVO_PADRAO = "sequencia.json"
COR = {
    "fundo": "#18191c",    
    "painel": "#1f2024",     # paineis laterais
    "campo": "#2a2c31",      # botoes, listas, campos
    "borda": "#383a41",      # linhas e hover
    "texto": "#e6e7ea",
    "mudo": "#8b8e97",       # textos secundarios
    "destaque": "#6ea8fe",   # unica cor de ação
    "destaque_hover": "#8dbbff",
    "sobre_destaque": "#0f1115",
    "ok": "#6fcf97",
    "erro": "#eb6b6b",
    "aviso": "#f2c94c",
}


def escolher_fonte(candidatas, padrao):
    instaladas = set(tkfont.families())
    return next((f for f in candidatas if f in instaladas), padrao)


def validar_passos(dados):
    #valida o conteudo do arquivo json e retorna a lista de passos
    passos = dados.get("passos") if isinstance(dados, dict) else dados
    if not isinstance(passos, list):
        raise ValueError("JSON inválido: esperado uma lista em 'passos'.")
    limpos = []
    for i, p in enumerate(passos, 1):
        tipo = p.get("tipo") if isinstance(p, dict) else None
        if tipo == "posicao":
            for k in ("base", "ombro", "cotovelo"):
                if not isinstance(p.get(k), (int, float)) or not 0 <= p[k] <= 180:
                    raise ValueError(f"Passo {i}: '{k}' deve ser um número de 0 a 180.")
        elif tipo == "garra":
            if p.get("acao") not in ("abrir", "fechar"):
                raise ValueError(f"Passo {i}: 'acao' deve ser 'abrir' ou 'fechar'.")
        elif tipo == "pausa":
            if not isinstance(p.get("segundos"), (int, float)) or p["segundos"] < 0:
                raise ValueError(f"Passo {i}: 'segundos' deve ser um número >= 0.")
        else:
            raise ValueError(f"Passo {i}: tipo desconhecido ({tipo!r}).")
        limpos.append(p)
    return limpos


class Slider(ttk.Frame):
    def __init__(self, master, texto, de, ate, inicial, resolucao, formato, comando):
        super().__init__(master)
        self.resolucao = resolucao
        self.formato = formato
        self.comando = comando

        topo = ttk.Frame(self)
        topo.pack(fill=tk.X)
        ttk.Label(topo, text=texto).pack(side=tk.LEFT)
        self.lbl_valor = ttk.Label(topo, style="Valor.TLabel")
        self.lbl_valor.pack(side=tk.RIGHT)

        self.var = tk.DoubleVar(value=inicial)
        ttk.Scale(self, from_=de, to=ate, variable=self.var,
                  command=self._ao_mover).pack(fill=tk.X, pady=(5, 0))
        self._atualizar_rotulo()

    def _arredondar(self, v):
        v = round(v / self.resolucao) * self.resolucao
        return int(round(v)) if self.resolucao >= 1 else round(v, 1)

    def _atualizar_rotulo(self):
        self.lbl_valor.config(text=self.formato.format(self.get()))

    def _ao_mover(self, _valor=None):
        self._atualizar_rotulo()
        self.comando()

    def get(self):
        return self._arredondar(self.var.get())

    def set(self, valor):
        self.var.set(valor)
        self._ao_mover()


class BracoRoboticoGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Braço Robótico · Cinemática Inversa")
        self.root.geometry("1240x760")
        self.root.minsize(1100, 680)
        self.root.configure(bg=COR["fundo"])

        self.serial_port = None
        self.angulos = None
        self.sequencia = []
        self.executando = False
        self.parar = threading.Event()

        self.configurar_tema()
        self.criar_interface()
        self.root.after(100, self.atualizar_calculo)

    def configurar_tema(self):
        self.fonte = escolher_fonte(
            ["Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "DejaVu Sans"], "TkDefaultFont")
        self.fonte_mono = escolher_fonte(
            ["Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"], "TkFixedFont")

        c = COR
        s = ttk.Style()
        s.theme_use("clam")

        s.configure(".", background=c["painel"], foreground=c["texto"],
                    font=(self.fonte, 10), borderwidth=0, focusthickness=0,
                    focuscolor=c["painel"])
        s.configure("TFrame", background=c["painel"])
        s.configure("TLabel", background=c["painel"], foreground=c["texto"])
        s.configure("Titulo.TLabel", font=(self.fonte, 13, "bold"))
        s.configure("Secao.TLabel", foreground=c["mudo"], font=(self.fonte, 8, "bold"))
        s.configure("Mudo.TLabel", foreground=c["mudo"], font=(self.fonte, 9))
        s.configure("Valor.TLabel", foreground=c["mudo"], font=(self.fonte_mono, 10))
        s.configure("Fundo.TLabel", background=c["fundo"], foreground=c["mudo"],
                    font=(self.fonte, 9))
        s.configure("TSeparator", background=c["borda"])

        base = dict(background=c["campo"], foreground=c["texto"], padding=(10, 8),
                    relief="flat", bordercolor=c["campo"], lightcolor=c["campo"],
                    darkcolor=c["campo"])
        s.configure("TButton", **base)
        s.map("TButton",
              background=[("disabled", c["painel"]), ("active", c["borda"])],
              foreground=[("disabled", c["borda"])],
              bordercolor=[("active", c["borda"])],
              lightcolor=[("active", c["borda"])], darkcolor=[("active", c["borda"])])

        s.configure("Destaque.TButton", background=c["destaque"],
                    foreground=c["sobre_destaque"], bordercolor=c["destaque"],
                    lightcolor=c["destaque"], darkcolor=c["destaque"],
                    padding=(10, 9), font=(self.fonte, 10, "bold"))
        s.map("Destaque.TButton",
              background=[("disabled", c["campo"]), ("active", c["destaque_hover"])],
              foreground=[("disabled", c["mudo"])],
              bordercolor=[("active", c["destaque_hover"])],
              lightcolor=[("active", c["destaque_hover"])],
              darkcolor=[("active", c["destaque_hover"])])

        s.configure("Perigo.TButton", foreground=c["erro"])
        s.map("Perigo.TButton", foreground=[("disabled", c["borda"])])

        # Slider
        s.configure("Horizontal.TScale", background=c["destaque"], troughcolor=c["campo"],
                    bordercolor=c["painel"], lightcolor=c["destaque"], darkcolor=c["destaque"])
        s.map("Horizontal.TScale", background=[("active", c["destaque_hover"])])

        # Campos
        s.configure("TCombobox", fieldbackground=c["campo"], background=c["campo"],
                    foreground=c["texto"], arrowcolor=c["mudo"], bordercolor=c["campo"],
                    lightcolor=c["campo"], darkcolor=c["campo"], padding=6,
                    selectbackground=c["campo"], selectforeground=c["texto"])
        s.map("TCombobox", fieldbackground=[("readonly", c["campo"])],
              foreground=[("readonly", c["texto"])])
        s.configure("TSpinbox", fieldbackground=c["campo"], background=c["campo"],
                    foreground=c["texto"], arrowcolor=c["mudo"], bordercolor=c["campo"],
                    lightcolor=c["campo"], darkcolor=c["campo"], padding=5)
        self.root.option_add("*TCombobox*Listbox.background", c["campo"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["texto"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["destaque"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", c["sobre_destaque"])

        s.configure("TCheckbutton", background=c["painel"], foreground=c["texto"],
                    indicatorbackground=c["campo"], indicatorforeground=c["destaque"],
                    indicatormargin=(0, 0, 6, 0))
        s.map("TCheckbutton", background=[("active", c["painel"])],
              indicatorbackground=[("selected", c["destaque"])])

        s.configure("Vertical.TScrollbar", background=c["campo"], troughcolor=c["painel"],
                    bordercolor=c["painel"], lightcolor=c["campo"], darkcolor=c["campo"],
                    arrowcolor=c["mudo"], gripcount=0)
        s.map("Vertical.TScrollbar", background=[("active", c["borda"])])


    def secao(self, pai, titulo):
        """Cabeçalho discreto de seção; devolve o frame para o conteúdo."""
        ttk.Label(pai, text=titulo.upper(), style="Secao.TLabel").pack(
            anchor=tk.W, pady=(18, 6))
        corpo = ttk.Frame(pai)
        corpo.pack(fill=tk.X)
        return corpo

    def definir_texto(self, label, texto, cor="texto"):
        label.config(text=texto, foreground=COR[cor])

    def criar_interface(self):
        painel_esq = ttk.Frame(self.root, width=320)
        painel_esq.pack(side=tk.LEFT, fill=tk.Y)
        painel_esq.pack_propagate(False)
        esq = ttk.Frame(painel_esq)
        esq.pack(fill=tk.BOTH, expand=True, padx=20, pady=16)

        ttk.Label(esq, text="Braço Robótico", style="Titulo.TLabel").pack(anchor=tk.W)
        ttk.Label(esq, text="Cinemática inversa", style="Mudo.TLabel").pack(anchor=tk.W)

        # === Conexão Serial ===
        corpo = self.secao(esq, "Conexão ESP32")
        self.combo_portas = ttk.Combobox(corpo, state="readonly")
        self.combo_portas.pack(fill=tk.X)
        self.atualizar_portas()

        btn_frame = ttk.Frame(corpo)
        btn_frame.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(btn_frame, text="Atualizar",
                   command=self.atualizar_portas).pack(side=tk.LEFT, expand=True, fill=tk.X)
        ttk.Button(btn_frame, text="Conectar",
                   command=self.conectar_serial).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=4)
        self.btn_desconectar = ttk.Button(btn_frame, text="Desconectar",
                                          command=self.desconectar_serial, state=tk.DISABLED)
        self.btn_desconectar.pack(side=tk.LEFT, expand=True, fill=tk.X)

        self.label_status = ttk.Label(corpo, text="● Desconectado", foreground=COR["erro"])
        self.label_status.pack(anchor=tk.W, pady=(8, 0))


        corpo = self.secao(esq, "Posição alvo")
        alcance = L1 + L2
        self.slider_x = Slider(corpo, "X  (trás ← 0 → frente)", -alcance, alcance, 6, 0.1,
                               "{:.1f} cm", self.atualizar_calculo)
        self.slider_x.pack(fill=tk.X, pady=(0, 10))
        self.slider_z = Slider(corpo, "Z  (altura da mesa)", 0, round(ALTURA_MAX, 1), 5.5, 0.1,
                               "{:.1f} cm", self.atualizar_calculo)
        self.slider_z.pack(fill=tk.X, pady=(0, 10))
        self.slider_rot = Slider(corpo, "Rotação da base", 0, 180, 90, 1,
                                 "{:.0f}°", self.atualizar_calculo)
        self.slider_rot.pack(fill=tk.X)

        corpo = self.secao(esq, "Ações")
        corpo.columnconfigure((0, 1), weight=1, uniform="acoes")
        ttk.Button(corpo, text="Vertical (90°)", command=self.posicao_vertical).grid(
            row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        ttk.Button(corpo, text="Abaixar", command=self.posicao_pegar).grid(
            row=1, column=0, sticky="ew", padx=(0, 2), pady=2)
        ttk.Button(corpo, text="Levantar", command=self.posicao_soltar).grid(
            row=1, column=1, sticky="ew", padx=(2, 0), pady=2)
        ttk.Button(corpo, text="Abrir garra",
                   command=lambda: self.enviar_comando(3, GARRA_ABERTA)).grid(
            row=2, column=0, sticky="ew", padx=(0, 2), pady=2)
        ttk.Button(corpo, text="Fechar garra",
                   command=lambda: self.enviar_comando(3, GARRA_FECHADA)).grid(
            row=2, column=1, sticky="ew", padx=(2, 0), pady=2)
        ttk.Button(corpo, text="Enviar para ESP32", style="Destaque.TButton",
                   command=self.enviar_esp32).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        corpo = self.secao(esq, "Ângulos dos servos")
        corpo.columnconfigure(1, weight=1)
        self.label_base = self._linha_angulo(corpo, 0, "Base")
        self.label_ombro = self._linha_angulo(corpo, 1, "Ombro")
        self.label_cotovelo = self._linha_angulo(corpo, 2, "Cotovelo")
        self.label_status_calc = ttk.Label(corpo, text="", wraplength=280)
        self.label_status_calc.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.criar_painel_sequencia()

        painel_dir = tk.Frame(self.root, bg=COR["fundo"])
        painel_dir.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        ttk.Label(painel_dir, text="Vista lateral  ·  frente = direita",
                  style="Fundo.TLabel").pack(anchor=tk.W, padx=24, pady=(18, 0))

        self.canvas = tk.Canvas(painel_dir, bg=COR["fundo"], highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.canvas.bind("<Configure>", self.atualizar_calculo)

        ttk.Label(painel_dir,
                  text=f"L1 = {L1} cm   ·   L2 = {L2} cm   ·   ombro a {ALTURA_BASE} cm   ·   "
                       f"alcance máx. {L1 + L2} cm",
                  style="Fundo.TLabel").pack(pady=(0, 14))

    def _linha_angulo(self, pai, linha, nome):
        ttk.Label(pai, text=nome, style="Mudo.TLabel").grid(row=linha, column=0, sticky="w", pady=2)
        valor = ttk.Label(pai, text="—", font=(self.fonte_mono, 12))
        valor.grid(row=linha, column=1, sticky="e", pady=2)
        return valor

    def criar_painel_sequencia(self):
        contorno = ttk.Frame(self.root, width=320)
        contorno.pack(side=tk.RIGHT, fill=tk.Y)
        contorno.pack_propagate(False)
        p = ttk.Frame(contorno)
        p.pack(fill=tk.BOTH, expand=True, padx=20, pady=16)

        ttk.Label(p, text="Sequência", style="Titulo.TLabel").pack(anchor=tk.W)
        ttk.Label(p, text="Grave posições e reproduza", style="Mudo.TLabel").pack(anchor=tk.W)

        corpo = self.secao(p, "Adicionar passo")
        ttk.Button(corpo, text="Salvar posição atual",
                   command=self.add_posicao).pack(fill=tk.X)

        lg = ttk.Frame(corpo)
        lg.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(lg, text="+ Abrir garra",
                   command=lambda: self.add_garra("abrir")).pack(
                       side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        ttk.Button(lg, text="+ Fechar garra",
                   command=lambda: self.add_garra("fechar")).pack(
                       side=tk.LEFT, expand=True, fill=tk.X, padx=(2, 0))

        lp = ttk.Frame(corpo)
        lp.pack(fill=tk.X, pady=(4, 0))
        self.var_pausa = tk.StringVar(value="1.0")
        ttk.Spinbox(lp, from_=0.1, to=30, increment=0.1, width=5,
                    textvariable=self.var_pausa).pack(side=tk.LEFT)
        ttk.Label(lp, text="s", style="Mudo.TLabel").pack(side=tk.LEFT, padx=(4, 8))
        ttk.Button(lp, text="+ Pausa", command=self.add_pausa).pack(
            side=tk.LEFT, expand=True, fill=tk.X)

        ttk.Label(p, text="PASSOS", style="Secao.TLabel").pack(anchor=tk.W, pady=(18, 6))
        fl = ttk.Frame(p)
        fl.pack(fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(fl, orient=tk.VERTICAL)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.lista = tk.Listbox(fl, selectmode=tk.SINGLE, exportselection=False,
                                font=(self.fonte_mono, 9), bg=COR["campo"], fg=COR["texto"],
                                selectbackground=COR["destaque"],
                                selectforeground=COR["sobre_destaque"],
                                relief="flat", borderwidth=0, highlightthickness=0,
                                activestyle="none", yscrollcommand=sb.set)
        self.lista.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.config(command=self.lista.yview)
        self.lista.bind("<Double-Button-1>", self.carregar_passo)

        ttk.Label(p, text="Duplo clique em uma posição para carregá-la nos sliders",
                  style="Mudo.TLabel", font=(self.fonte, 8), wraplength=280).pack(
                      anchor=tk.W, pady=(6, 0))

        fe = ttk.Frame(p)
        fe.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(fe, text="▲", width=3, command=lambda: self.mover_passo(-1)).pack(side=tk.LEFT)
        ttk.Button(fe, text="▼", width=3, command=lambda: self.mover_passo(1)).pack(
            side=tk.LEFT, padx=4)
        ttk.Button(fe, text="Remover", command=self.remover_passo).pack(
            side=tk.LEFT, expand=True, fill=tk.X)
        ttk.Button(fe, text="Limpar", command=self.limpar_sequencia).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(4, 0))

        ff = ttk.Frame(p)
        ff.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(ff, text="Salvar JSON", command=self.salvar_json).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        ttk.Button(ff, text="Carregar JSON", command=self.carregar_json).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(2, 0))

        ttk.Separator(p).pack(fill=tk.X, pady=14)


        fx = ttk.Frame(p)
        fx.pack(fill=tk.X)
        self.btn_exec = ttk.Button(fx, text="Executar", style="Destaque.TButton",
                                   command=self.executar_sequencia)
        self.btn_exec.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        self.btn_parar = ttk.Button(fx, text="Parar", style="Perigo.TButton",
                                    command=self.parar_sequencia, state=tk.DISABLED)
        self.btn_parar.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(2, 0))

        self.var_loop = tk.BooleanVar(value=False)
        ttk.Checkbutton(p, text="Repetir em loop", variable=self.var_loop).pack(
            anchor=tk.W, pady=(10, 0))

        self.label_seq_status = ttk.Label(p, text="Sequência vazia", style="Mudo.TLabel",
                                          wraplength=280)
        self.label_seq_status.pack(anchor=tk.W, pady=(6, 0))

    def atualizar_portas(self):
        portas = [p.device for p in serial.tools.list_ports.comports()]
        self.combo_portas['values'] = portas
        if portas:
            self.combo_portas.set(portas[0])

    def conectar_serial(self):
        try:
            porta = self.combo_portas.get()
            if not porta:
                messagebox.showerror("Erro", "Selecione uma porta!")
                return
            self.serial_port = serial.Serial(porta, 115200, timeout=1)
            time.sleep(2)  # ESP32 reseta ao abrir a serial
            self.serial_port.reset_input_buffer()
            self.definir_texto(self.label_status, "● Conectado", "ok")
            self.btn_desconectar.config(state=tk.NORMAL)
        except Exception as e:
            self.serial_port = None
            messagebox.showerror("Erro", f"Falha ao conectar:\n{e}")

    def desconectar_serial(self):
        if self.executando:
            self.parar.set()
        if self.serial_port:
            try:
                self.serial_port.close()
            except Exception:
                pass
            self.serial_port = None
        self.definir_texto(self.label_status, "● Desconectado", "erro")
        self.btn_desconectar.config(state=tk.DISABLED)

    def enviar_comando(self, servo, angulo):
        if self.executando:
            messagebox.showwarning("Aviso", "Sequência em execução. Pare antes.")
            return False
        if not (self.serial_port and self.serial_port.is_open):
            messagebox.showwarning("Aviso", "Conecte ao ESP32 primeiro!")
            return False
        try:
            self.serial_port.write(f"{servo} {int(round(angulo))}\n".encode())
            return True
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao enviar:\n{e}")
            return False

    # =====================================================================
    # CINEMÁTICA (plano frente/trás + altura)
    # =====================================================================
    # Todos os servos em 90° => braço reto para cima.
    #   t1 = inclinação do braço vs vertical (+ = frente, - = trás)
    #   t2 = dobra do cotovelo (+ = antebraço dobra p/ frente, - = p/ trás)
    #   antebraço vs vertical = t1 + t2
    """
    Calcula a cinemática inversa
    todos os servos em 90 graus o braco tem que ficar reto para cima
    """
    def cinematica_inversa(self, x, z):
        """Retorna (ombro, cotovelo) em ângulos de servo, ou None."""
        zs = z - ALTURA_BASE
        d = math.hypot(x, zs)

        if d > (L1 + L2) + TOL or d < abs(L1 - L2) - TOL or d < 1e-6:
            return None
        d = min(d, L1 + L2)

        def acos_deg(v):
            return math.degrees(math.acos(max(-1.0, min(1.0, v))))

        gamma = acos_deg((L1**2 + L2**2 - d**2) / (2 * L1 * L2))
        beta = acos_deg((L1**2 + d**2 - L2**2) / (2 * L1 * d))
        phi = math.degrees(math.atan2(x, zs))
        dobra = 180 - gamma

        validas = []
        for t1, t2 in ((phi - beta, dobra), (phi + beta, -dobra)):
            if abs(t1) <= 90 + TOL and abs(t2) <= 90 + TOL:
                validas.append((L1 * math.cos(math.radians(t1)), t1, t2))
        if not validas:
            return None

        _, t1, t2 = max(validas)
        return 90 + SINAL_OMBRO * t1, 90 + SINAL_COTOVELO * t2

    def atualizar_calculo(self, event=None):
        x, z = self.slider_x.get(), self.slider_z.get()
        base = self.slider_rot.get()
        resultado = self.cinematica_inversa(x, z)

        self.label_base.config(text=f"{base:.0f}°")
        if resultado:
            ombro, cotovelo = resultado
            self.label_ombro.config(text=f"{ombro:.1f}°")
            self.label_cotovelo.config(text=f"{cotovelo:.1f}°")
            self.definir_texto(self.label_status_calc, "Posição alcançável", "ok")
            self.angulos = (base, ombro, cotovelo)
            self.desenhar_braco(x, z, ombro, cotovelo, True)
        else:
            self.label_ombro.config(text="—")
            self.label_cotovelo.config(text="—")
            self.definir_texto(self.label_status_calc,
                               "Fora do alcance (limite ±90° dos servos)", "erro")
            self.angulos = None
            self.desenhar_braco(x, z, 90, 90, False)


    def desenhar_braco(self, x, z, ombro, cotovelo, valido=True):
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 50 or h < 50:
            return
        e = min(w, h) / 22
        f = self.fonte

        cx = w / 2
        cy = h / 2 - 2 * e
        mesa_y = cy + ALTURA_BASE * e

        alvo_x = cx + x * e
        alvo_y = cy - (z - ALTURA_BASE) * e

        # mesa e área de alcance
        c.create_line(0, mesa_y, w, mesa_y, fill=COR["borda"], width=1)
        c.create_text(24, mesa_y + 14, text="mesa", fill=COR["mudo"], font=(f, 8), anchor="w")
        raio = (L1 + L2) * e
        c.create_oval(cx - raio, cy - raio, cx + raio, cy + raio,
                      outline=COR["borda"], dash=(2, 5))

        # coluna da base
        c.create_line(cx, mesa_y, cx, cy, fill=COR["campo"], width=10, capstyle=tk.ROUND)

        if valido:
            t1 = math.radians(SINAL_OMBRO * (ombro - 90))
            t2 = math.radians(SINAL_COTOVELO * (cotovelo - 90))
            a2 = t1 + t2

            ex = cx + L1 * math.sin(t1) * e
            ey = cy - L1 * math.cos(t1) * e
            gx = ex + L2 * math.sin(a2) * e
            gy = ey - L2 * math.cos(a2) * e

            c.create_line(cx, cy, ex, ey, ex, ey, gx, gy, fill=COR["texto"],
                          width=5, capstyle=tk.ROUND, joinstyle=tk.ROUND)
            for px, py, r_ in ((cx, cy, 8), (ex, ey, 6)):
                c.create_oval(px - r_, py - r_, px + r_, py + r_,
                              fill=COR["fundo"], outline=COR["destaque"], width=2)
            c.create_oval(gx - 5, gy - 5, gx + 5, gy + 5, fill=COR["destaque"], outline="")
            c.create_text(cx, cy + 20, text="ombro", fill=COR["mudo"], font=(f, 8))
            c.create_text(ex, ey - 14, text="cotovelo", fill=COR["mudo"], font=(f, 8))
            c.create_text(gx, gy - 14, text="ponta", fill=COR["mudo"], font=(f, 8))
            cor_alvo = COR["destaque"]
        else:
            c.create_oval(cx - 8, cy - 8, cx + 8, cy + 8,
                          fill=COR["fundo"], outline=COR["mudo"], width=2)
            cor_alvo = COR["erro"]

        # alvo
        c.create_line(alvo_x - 7, alvo_y - 7, alvo_x + 7, alvo_y + 7, fill=cor_alvo, width=2)
        c.create_line(alvo_x - 7, alvo_y + 7, alvo_x + 7, alvo_y - 7, fill=cor_alvo, width=2)
        c.create_text(alvo_x, alvo_y - 16, text=f"x={x}  z={z}", fill=cor_alvo, font=(f, 8))


    def posicao_vertical(self):
        self.slider_x.set(0)
        self.slider_z.set(round(ALTURA_MAX, 1))
        self.slider_rot.set(90)
        for servo in (0, 1, 2):
            self.enviar_comando(servo, 90)

    def posicao_pegar(self):
        self.slider_x.set(6)
        self.slider_z.set(2.0)

    def posicao_soltar(self):
        self.slider_x.set(6)
        self.slider_z.set(8.0)

    def enviar_esp32(self):
        if not self.angulos:
            messagebox.showwarning("Aviso", "Posição não alcançável!")
            return
        base, ombro, cotovelo = self.angulos
        if self.serial_port and self.serial_port.is_open:
            for servo, ang in ((0, base), (1, ombro), (2, cotovelo)):
                self.enviar_comando(servo, ang)
        else:
            messagebox.showinfo("Comandos (copie manualmente)",
                                f"0 {base:.0f}\n1 {ombro:.0f}\n2 {cotovelo:.0f}")

    def descrever(self, p):
        if p["tipo"] == "posicao":
            return (f"POS  B{p['base']:>3.0f} O{p['ombro']:>3.0f} C{p['cotovelo']:>3.0f}"
                    f"  (x={p.get('x', '?')}, z={p.get('z', '?')})")
        if p["tipo"] == "garra":
            return "GARRA " + ("ABRIR" if p["acao"] == "abrir" else "FECHAR")
        return f"PAUSA {p['segundos']:.1f} s"

    def atualizar_lista(self, selecionar=None):
        self.lista.delete(0, tk.END)
        for i, p in enumerate(self.sequencia, 1):
            self.lista.insert(tk.END, f"{i:02d}. {self.descrever(p)}")
        if selecionar is not None and 0 <= selecionar < len(self.sequencia):
            self.lista.selection_set(selecionar)
            self.lista.see(selecionar)
        n = len(self.sequencia)
        self.definir_texto(self.label_seq_status,
                           f"{n} passo(s)" if n else "Sequência vazia", "mudo")

    def _adicionar(self, passo):
        self.sequencia.append(passo)
        self.atualizar_lista(selecionar=len(self.sequencia) - 1)

    def add_posicao(self):
        if not self.angulos:
            messagebox.showwarning("Aviso", "Posição não alcançável!")
            return
        base, ombro, cotovelo = self.angulos
        self._adicionar({
            "tipo": "posicao",
            "base": int(round(base)),
            "ombro": int(round(ombro)),
            "cotovelo": int(round(cotovelo)),
            "x": self.slider_x.get(),
            "z": self.slider_z.get(),
        })

    def add_garra(self, acao):
        self._adicionar({"tipo": "garra", "acao": acao})

    def add_pausa(self):
        try:
            seg = float(self.var_pausa.get().replace(",", "."))
            if seg < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Aviso", "Valor de pausa inválido.")
            return
        self._adicionar({"tipo": "pausa", "segundos": seg})

    def _selecionado(self):
        sel = self.lista.curselection()
        return sel[0] if sel else None

    def mover_passo(self, delta):
        i = self._selecionado()
        if i is None or self.executando:
            return
        j = i + delta
        if 0 <= j < len(self.sequencia):
            self.sequencia[i], self.sequencia[j] = self.sequencia[j], self.sequencia[i]
            self.atualizar_lista(selecionar=j)

    def remover_passo(self):
        i = self._selecionado()
        if i is None or self.executando:
            return
        del self.sequencia[i]
        self.atualizar_lista(selecionar=min(i, len(self.sequencia) - 1))

    def limpar_sequencia(self):
        if self.executando or not self.sequencia:
            return
        if messagebox.askyesno("Limpar", "Apagar todos os passos?"):
            self.sequencia.clear()
            self.atualizar_lista()

    def carregar_passo(self, event=None):
        i = self._selecionado()
        if i is None:
            return
        p = self.sequencia[i]
        if p["tipo"] == "posicao" and "x" in p and "z" in p:
            self.slider_x.set(p["x"])
            self.slider_z.set(p["z"])
            self.slider_rot.set(p["base"])

    def salvar_json(self):
        if not self.sequencia:
            messagebox.showwarning("Aviso", "Nenhum passo para salvar.")
            return
        caminho = filedialog.asksaveasfilename(
            defaultextension=".json", initialfile=ARQUIVO_PADRAO,
            filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump({"versao": 1, "passos": self.sequencia},
                          f, indent=2, ensure_ascii=False)
            self.definir_texto(self.label_seq_status, f"Salvo em {caminho}", "ok")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao salvar:\n{e}")

    def carregar_json(self):
        if self.executando:
            return
        caminho = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "r", encoding="utf-8") as f:
                self.sequencia = validar_passos(json.load(f))
            self.atualizar_lista(selecionar=0)
            self.definir_texto(self.label_seq_status,
                               f"{len(self.sequencia)} passo(s) carregado(s)", "ok")
        except Exception as e:
            messagebox.showerror("Erro", f"Falha ao carregar:\n{e}")


    def executar_sequencia(self):
        if self.executando:
            return
        if not self.sequencia:
            messagebox.showwarning("Aviso", "Sequência vazia.")
            return
        if not (self.serial_port and self.serial_port.is_open):
            messagebox.showwarning("Aviso", "Conecte ao ESP32 primeiro!")
            return

        self.executando = True
        self.parar.clear()
        self.btn_exec.config(state=tk.DISABLED)
        self.btn_parar.config(state=tk.NORMAL)

        passos = list(self.sequencia)
        repetir = self.var_loop.get()
        threading.Thread(target=self._rodar, args=(passos, repetir),
                         daemon=True).start()

    def parar_sequencia(self):
        self.parar.set()
        self.definir_texto(self.label_seq_status, "Parando após o movimento atual…", "aviso")

    def _rodar(self, passos, repetir):
        erro = None
        try:
            while not self.parar.is_set():
                for i, p in enumerate(passos):
                    if self.parar.is_set():
                        break
                    self.root.after(0, self._destacar, i, len(passos))
                    self._executar_passo(p)
                    self.parar.wait(PAUSA_ENTRE_PASSOS)
                if not repetir:
                    break
        except Exception as e:
            erro = str(e)
        self.root.after(0, self._fim_execucao, erro)

    def _executar_passo(self, p):
        if p["tipo"] == "posicao":
            for servo, ang in ((0, p["base"]), (1, p["ombro"]), (2, p["cotovelo"])):
                if self.parar.is_set():
                    return
                self._cmd(servo, ang)
        elif p["tipo"] == "garra":
            self._cmd(3, GARRA_ABERTA if p["acao"] == "abrir" else GARRA_FECHADA)
        elif p["tipo"] == "pausa":
            self.parar.wait(p["segundos"])

    def _cmd(self, servo, angulo, timeout=15):
        """Envia 'servo angulo' e espera o ESP32 responder que terminou."""
        sp = self.serial_port
        if not (sp and sp.is_open):
            raise RuntimeError("Serial desconectada.")
        sp.reset_input_buffer()
        sp.write(f"{servo} {int(round(angulo))}\n".encode())
        fim = time.time() + timeout
        while time.time() < fim:
            linha = sp.readline().decode(errors="ignore").strip()
            if linha.startswith("Servo") or linha.startswith("Erro"):
                return
        raise RuntimeError(
            "O ESP32 não confirmou o movimento. Confira se o main.cpp "
            "mais recente foi gravado.")

    def _destacar(self, i, total):
        self.lista.selection_clear(0, tk.END)
        self.lista.selection_set(i)
        self.lista.see(i)
        self.definir_texto(self.label_seq_status,
                           f"Executando passo {i + 1}/{total}", "ok")

    def _fim_execucao(self, erro):
        self.executando = False
        self.btn_exec.config(state=tk.NORMAL)
        self.btn_parar.config(state=tk.DISABLED)
        if erro:
            self.definir_texto(self.label_seq_status, "Erro na execução", "erro")
            messagebox.showerror("Erro", erro)
        else:
            if self.parar.is_set():
                self.definir_texto(self.label_seq_status, "Parado", "mudo")
            else:
                self.definir_texto(self.label_seq_status, "Sequência concluída", "ok")


if __name__ == "__main__":
    root = tk.Tk()
    BracoRoboticoGUI(root)
    root.mainloop()
