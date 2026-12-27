package dev.utl.energy;

import android.app.Activity;
import android.os.*;
import android.content.*;
import android.provider.Settings;
import android.net.Uri;
import android.media.projection.*;
import android.widget.*;
import android.view.*;
import android.content.pm.PackageManager;

public final class MainActivity extends Activity {
    private Button start;
    private int dp(int n){ return Math.round(n*getResources().getDisplayMetrics().density); }

    @Override protected void onCreate(Bundle b){
        super.onCreate(b);
        ScrollView page=new ScrollView(this);
        LinearLayout col=new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(24),dp(64),dp(24),dp(56));
        page.setBackgroundColor(0xff17191b);
        page.addView(col);
        label(col,"UTL   /   0.9 · Android",15,0xffffe13a);
        label(col,"체력 추적",32,0xffffffff);
        label(col,"세로 화면에서 시작하세요. 다른 앱 위에 표시를 허용하고 화면 공유에서 ‘전체 화면’을 선택하세요. 게임으로 돌아가 패널의 영역 버튼으로 체력 숫자와 바를 차례로 지정합니다.",17,0xffeeeeee);
        label(col,"화면 공유 중에는 다른 앱과 알림도 캡처 범위에 들어갑니다. 지정한 두 영역만 기기에서 분석합니다. 녹화 파일을 만들거나 화면을 서버에 보내지 않습니다. 일시정지는 판독만 멈춥니다. 공유를 끝내려면 종료를 누르세요.",15,0xffb6bdc5);
        start=new Button(this);
        start.setBackgroundColor(0xffffe13a); start.setTextColor(0xff17191b);
        start.setOnClickListener(v->begin());
        col.addView(start);
        Button stop=new Button(this);stop.setText("화면 공유 종료");
        stop.setOnClickListener(v->stopService(new Intent(this,Capture.class)));
        col.addView(stop);
        setContentView(page);
    }

    private void label(LinearLayout col,String s,int size,int color){
        TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        t.setPadding(0,0,0,dp(20));t.setLineSpacing(0,1.18f);col.addView(t);
    }
    @Override protected void onResume(){
        super.onResume();
        start.setText(Settings.canDrawOverlays(this)?"화면 공유 시작":"다른 앱 위에 표시 허용");
    }
    private void begin(){
        if(!Settings.canDrawOverlays(this)){
            startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,Uri.parse("package:"+getPackageName())));
            return;
        }
        if(Build.VERSION.SDK_INT>=33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=PackageManager.PERMISSION_GRANTED
            && !getPreferences(0).getBoolean("notified",false)){
            getPreferences(0).edit().putBoolean("notified",true).apply();
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},7);
            return;
        }
        MediaProjectionManager pm=getSystemService(MediaProjectionManager.class);
        Intent permission=Build.VERSION.SDK_INT>=34
            ?pm.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
            :pm.createScreenCaptureIntent();
        startActivityForResult(permission,9);
    }
    @Override protected void onActivityResult(int req,int result,Intent data){
        super.onActivityResult(req,result,data);
        if(req==9 && result==RESULT_OK && data!=null){
            startForegroundService(new Intent(this,Capture.class).putExtra("grant",data));
            moveTaskToBack(true);
        }
    }
}
