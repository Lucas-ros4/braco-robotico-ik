# Braço Robótico · Cinemática Inversa

Controle um braço robótico de 3 eixos + garra por uma interface gráfica simples. Você escolhe **onde** a ponta do braço deve ir, e o programa calcula os ângulos dos servos por cinemática inversa e envia para um ESP32. Dá para **gravar uma sequência de movimentos, salvar em JSON e executar depois**.

<p align="center">
  <img width="1920" height="1080" alt="Screenshot from 2026-12-19 21-08-23" src="https://github.com/user-attachments/assets/295a1c8f-00a3-407c-a60a-5740c8879959" />

</p>

---

## Demonstração

> 🎥 **Vídeo em breve**

<!-- 
[![Assista à demonstração](docs/thumb.png)](https://www.youtube.com/watch?v=SEU_VIDEO)
-->

---

## Recursos

- **Posição alvo:** defina X (frente/trás), Z (altura) e a rotação da base com sliders
- **Cinemática inversa em tempo real:** ângulos do ombro e do cotovelo calculados na hora
- **Vista lateral do braço:** desenho ao vivo, com a área de alcance e o alvo marcado
- **Aviso de alcance:** se a posição não for alcançável, a interface mostra e bloqueia o envio
- **Sequências de movimentos:** grave posições, ações da garra e pausas, e reproduza quando quiser
- **Salvar e carregar em JSON:** seus movimentos ficam guardados em arquivo e podem ser reutilizados
- **Execução com confirmação:** cada passo só avança depois que o ESP32 confirma o movimento

---

## Gravando e executando sequências

Você não precisa mover o braço sempre na mão: monte uma rotina, salve e repita quando quiser.

1. **Posicione o braço** com os sliders (X, Z e rotação da base).
2. Clique em **Salvar posição atual** para gravar esse ponto como um passo.
3. Adicione outros tipos de passo:
   - **+ Abrir garra** / **+ Fechar garra**
   - **+ Pausa**, com o tempo em segundos
4. Organize a lista com **▲ ▼**, **Remover** e **Limpar**.
5. Clique em **Salvar JSON** para guardar a sequência em um arquivo.
6. Em outro momento, use **Carregar JSON** para trazer a rotina de volta.
7. Clique em **Executar**. Marque **Repetir em loop** para rodar continuamente e use **Parar** para interromper (o braço termina o movimento atual antes de parar).

> **Dica:** dê um duplo clique em um passo de posição na lista para carregá-lo de volta nos sliders e ajustá-lo.

Um exemplo de sequência fica assim (formato completo [mais abaixo](#formato-do-json-de-sequência)):

```json
{
  "versao": 1,
  "passos": [
    { "tipo": "posicao", "base": 90, "ombro": 120, "cotovelo": 70, "x": 6.0, "z": 2.0 },
    { "tipo": "garra", "acao": "fechar" },
    { "tipo": "pausa", "segundos": 1.0 },
    { "tipo": "posicao", "base": 90, "ombro": 100, "cotovelo": 80, "x": 6.0, "z": 8.0 },
    { "tipo": "garra", "acao": "abrir" }
  ]
}
```

---

## Modelos 3D

<!--
  Coloque os arquivos na pasta modelos-3d/ e adicione imagens de preview em docs/.
  Formatos comuns: .stl (impressão), .step (edição CAD), .f3d / .sldprt (arquivos nativos).
-->

> 🧩 **Modelos em breve**

---

## Hardware

| Item | Função |
| --- | --- |
| ESP32 | Recebe os comandos pela serial e controla os servos |
| Driver PCA9685 (Adafruit PWM Servo Driver) | Gera os sinais PWM dos servos via I²C |
| 4 servomotores | Base, ombro, cotovelo e garra |
| Fonte para os servos | 5v |

---
## Formato do JSON de sequência

| Tipo de passo | Campos | Regras |
| --- | --- | --- |
| `posicao` | `base`, `ombro`, `cotovelo` (e opcionalmente `x`, `z`) | ângulos de 0 a 180 |
| `garra` | `acao` | `"abrir"` ou `"fechar"` |
| `pausa` | `segundos` | número maior ou igual a 0 |

Ao carregar um arquivo, a interface valida cada passo e avisa qual está errado.

---



---

## Licença

_Escolha uma licença (por exemplo, MIT) e adicione o arquivo `LICENSE`._
