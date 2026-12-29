// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;
import android.app.Activity;import android.content.*;import android.net.Uri;import android.os.*;import android.view.Gravity;import android.widget.*;
import java.net.*;
/** Startet den Dienst und oeffnet die Oberflaeche im Browser: dort gehen Herunterladen, Dateiauswahl und Zoom wie am Rechner. */
public class Start extends Activity{
 private static final String U="http://localhost:8770/";private TextView t;private Button auf;private final Handler h=new Handler(Looper.getMainLooper());private boolean gezeigt,ende;
 protected void onCreate(Bundle b){super.onCreate(b);gezeigt=b!=null;int d=(int)(24*getResources().getDisplayMetrics().density);
  LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);l.setGravity(Gravity.CENTER);l.setPadding(d,d,d,d);
  TextView k=new TextView(this);k.setText("Ampsteuerung");k.setTextSize(28);k.setGravity(Gravity.CENTER);t=new TextView(this);t.setTextSize(17);t.setGravity(Gravity.CENTER);t.setPadding(0,d/2,0,d);
  auf=new Button(this);auf.setText("Oberfläche öffnen");auf.setEnabled(false);auf.setOnClickListener(v->zeigen());Button z=new Button(this);z.setText("Programm beenden");z.setOnClickListener(v->{ende=true;startService(new Intent(this,Dienst.class).setAction("ende"));t.setText("Beendet. Die Amps behalten ihren Stand.");auf.setEnabled(false);});
  TextView i=new TextView(this);i.setText("Das Handy muss im WLAN der Amps sein. Beobachtung und Aufzeichnung laufen weiter, bis du hier oder in der Oberfläche beendest.");i.setTextSize(14);i.setPadding(0,d,0,0);i.setGravity(Gravity.CENTER);
  for(android.view.View v:new android.view.View[]{k,t,auf,z,i})l.addView(v);setContentView(l);
  if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=0)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},1);}
 protected void onResume(){super.onResume();if(!ende)los();}
 private void los(){Intent s=new Intent(this,Dienst.class);if(!Dienst.laeuft)gezeigt=false;if(Build.VERSION.SDK_INT>=26)startForegroundService(s);else startService(s);t.setText("Startet …");
  new Thread(()->{for(int n=0;n<240&&!ende;n++){if(!Dienst.fehler.isEmpty()){melden("Start fehlgeschlagen: "+Dienst.fehler,false);return;}
   try{HttpURLConnection c=(HttpURLConnection)new URL("http://127.0.0.1:8770/wer").openConnection(Proxy.NO_PROXY);c.setConnectTimeout(800);c.setReadTimeout(1500);if(c.getResponseCode()==200){melden("Läuft",true);return;}}catch(Exception e){}
   SystemClock.sleep(500);}if(!ende)melden("Das Programm antwortet nicht. Bitte beenden und neu starten.",false);}).start();}
 private void melden(String s,boolean ok){h.post(()->{t.setText(s);auf.setEnabled(ok);if(ok&&!gezeigt&&hasWindowFocus()){gezeigt=true;zeigen();}});}
 private void zeigen(){try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(U)));}catch(ActivityNotFoundException e){t.setText("Kein Browser gefunden. Adresse: "+U);}}
}
