// UNO R3, LED RGB de catode comu. Una resistencia per color.
// Blau:9; verd:10; vermell:11; pota comuna:GND.
// Compatible amb el programa ja provat per l'usuari.
const byte BLAU=9, VERD=10, VERMELL=11;
char missatge[32];
byte posicio=0;
bool desbordat=false;
void setup() {
  pinMode(BLAU,OUTPUT);pinMode(VERD,OUTPUT);pinMode(VERMELL,OUTPUT);
  analogWrite(BLAU,0);analogWrite(VERD,0);analogWrite(VERMELL,0);
  Serial.begin(115200);
}
void loop() {
  while(Serial.available()) {
    char c=Serial.read();
    if(c=='\n') {
      missatge[posicio]='\0';
      int r,g,b;
      if(!desbordat && sscanf(missatge,"%d %d %d",&r,&g,&b)==3) {
        analogWrite(VERMELL,constrain(r,0,255));
        analogWrite(VERD,constrain(g,0,255));
        analogWrite(BLAU,constrain(b,0,255));
        Serial.println("Color rebut");
      }
      posicio=0;desbordat=false;
    } else if(c!='\r') {
      if(posicio<sizeof(missatge)-1) missatge[posicio++]=c;
      else desbordat=true;
    }
  }
}
