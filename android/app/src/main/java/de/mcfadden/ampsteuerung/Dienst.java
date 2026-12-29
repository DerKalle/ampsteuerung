// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
package de.mcfadden.ampsteuerung;
import android.app.*;import android.content.*;import android.content.pm.ServiceInfo;import android.net.*;import android.net.wifi.WifiManager;import android.os.*;
import com.chaquo.python.*;import com.chaquo.python.android.AndroidPlatform;
import java.io.*;import java.util.zip.*;
/** Haelt das Programm am Leben, solange es laeuft, und bindet es ans WLAN der Amps (auch wenn dieses kein Internet hat). */
public class Dienst extends Service{
 static volatile String fehler="";static volatile boolean laeuft;
 private WifiManager.MulticastLock m;private WifiManager.WifiLock w;private PowerManager.WakeLock p;
 public IBinder onBind(Intent i){return null;}
 public int onStartCommand(Intent i,int f,int id){
  if(i!=null&&"ende".equals(i.getAction())){new Thread(()->{try{if(Python.isStarted())Python.getInstance().getModule("start").callAttr("halt");}catch(Throwable t){}}).start();if(!laeuft)stopSelf();return START_NOT_STICKY;}
  NotificationManager n=getSystemService(NotificationManager.class);Notification.Builder b;
  if(Build.VERSION.SDK_INT>=26){n.createNotificationChannel(new NotificationChannel("l","Läuft",NotificationManager.IMPORTANCE_LOW));b=new Notification.Builder(this,"l");}else b=new Notification.Builder(this);
  int fl=PendingIntent.FLAG_IMMUTABLE;
  b.setSmallIcon(R.drawable.klein).setContentTitle("Ampsteuerung läuft").setContentText("Antippen zum Öffnen").setOngoing(true).setContentIntent(PendingIntent.getActivity(this,0,new Intent(this,Start.class),fl))
   .addAction(new Notification.Action.Builder(null,"Beenden",PendingIntent.getService(this,1,new Intent(this,Dienst.class).setAction("ende"),fl)).build());
  if(Build.VERSION.SDK_INT>=29)startForeground(1,b.build(),ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);else startForeground(1,b.build());
  if(!laeuft){laeuft=true;fehler="";new Thread(this::lauf).start();}
  return START_NOT_STICKY;}
 private void lauf(){try{
   WifiManager wm=(WifiManager)getApplicationContext().getSystemService(WIFI_SERVICE);
   if(wm!=null){m=wm.createMulticastLock("amp");m.acquire();w=wm.createWifiLock(Build.VERSION.SDK_INT>=29?WifiManager.WIFI_MODE_FULL_LOW_LATENCY:WifiManager.WIFI_MODE_FULL_HIGH_PERF,"amp");w.acquire();}
   p=getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"amp:lauf");p.acquire();
   netz();File z=auspacken();if(!Python.isStarted())Python.start(new AndroidPlatform(this));
   fehler=Python.getInstance().getModule("start").callAttr("lauf",z.getAbsolutePath()).toString();
  }catch(Throwable t){fehler=String.valueOf(t);android.util.Log.e("Ampsteuerung","Start",t);}
  laeuft=false;stopForeground(true);stopSelf();if(fehler.isEmpty())new Handler(Looper.getMainLooper()).postDelayed(()->System.exit(0),600);}
 /** LAN-Adapter vor WLAN; ohne beides bleibt die Vorgabe des Systems. */
 private void netz(){ConnectivityManager c=getSystemService(ConnectivityManager.class);
  for(int t:new int[]{NetworkCapabilities.TRANSPORT_WIFI,NetworkCapabilities.TRANSPORT_ETHERNET})
   try{c.registerNetworkCallback(new NetworkRequest.Builder().addTransportType(t).removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(),new ConnectivityManager.NetworkCallback(){
    public void onAvailable(Network n){if(t==NetworkCapabilities.TRANSPORT_ETHERNET||!lan(c))c.bindProcessToNetwork(n);}
    public void onLost(Network n){if(n.equals(c.getBoundNetworkForProcess()))c.bindProcessToNetwork(null);}});}catch(RuntimeException e){}}
 private boolean lan(ConnectivityManager c){Network n=c.getBoundNetworkForProcess();NetworkCapabilities k=n==null?null:c.getNetworkCapabilities(n);return k!=null&&k.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET);}
 /** Programmdateien liegen als ZIP in der App. Eigene Daten und eigene Presets werden nie ueberschrieben. */
 private File auspacken()throws IOException{File z=new File(getFilesDir(),"programm");z.mkdirs();
  try(ZipInputStream i=new ZipInputStream(getAssets().open("programm.zip"))){ZipEntry e;byte[] b=new byte[65536];
   while((e=i.getNextEntry())!=null){File f=new File(z,e.getName());if(!f.getCanonicalPath().startsWith(z.getCanonicalPath()+"/"))continue;if(e.isDirectory()){f.mkdirs();continue;}f.getParentFile().mkdirs();
    try(FileOutputStream o=new FileOutputStream(f)){int n;while((n=i.read(b))>0)o.write(b,0,n);}}}return z;}
 public void onDestroy(){try{if(m!=null)m.release();if(w!=null)w.release();if(p!=null)p.release();}catch(RuntimeException e){}super.onDestroy();}
}
