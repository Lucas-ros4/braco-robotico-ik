#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver();

#define PULSO_MIN  500
#define PULSO_MAX  2400
#define VELOCIDADE 15   // ms por grau

int posicaoAtual[4] = {90, 90, 90, 90};

int usParaPCA(int us) {
  return map(us, 0, 20000, 0, 4096);
}

void setServo(int num, int angulo) {
  int pulso = map(angulo, 0, 180, PULSO_MIN, PULSO_MAX);
  pwm.setPWM(num, 0, usParaPCA(pulso));
}

void moverSuave(int num, int destino) {
  destino = constrain(destino, 0, (num == 3) ? 90 : 180); // garra: 0 fechada, 90 aberta
  int inicio = posicaoAtual[num];

  if (inicio < destino) {
    for (int p = inicio; p <= destino; p++) {
      setServo(num, p);
      delay(VELOCIDADE);
    }
  } else {
    for (int p = inicio; p >= destino; p--) {
      setServo(num, p);
      delay(VELOCIDADE);
    }
  }
  posicaoAtual[num] = destino;
}

void setup() {
  Serial.begin(115200);
  Serial.println("Braco Robotico - VS Code + PlatformIO");

  pwm.begin();
  pwm.setPWMFreq(50);

  for (int i = 0; i < 4; i++) {
    setServo(i, 90);
  }

  Serial.println("Digite: servo angulo (ex: 0 90)");
}

void loop() {
  if (Serial.available() > 0) {
    // Lê uma linha inteira por vez: comandos enfileirados NÃO são descartados
    String linha = Serial.readStringUntil('\n');
    linha.trim();
    if (linha.length() == 0) return;

    int servo, angulo;
    if (sscanf(linha.c_str(), "%d %d", &servo, &angulo) == 2 &&
        servo >= 0 && servo <= 3) {
      moverSuave(servo, angulo);
      Serial.printf("Servo %d -> %d\n", servo, posicaoAtual[servo]);
    } else {
      Serial.println("Erro: use 'servo angulo' (servo 0-3)");
    }
  }
}