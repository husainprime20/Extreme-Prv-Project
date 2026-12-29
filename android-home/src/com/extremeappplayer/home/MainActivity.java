package com.extremeappplayer.home;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.BaseAdapter;
import android.widget.GridView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * Extreme Game Center - the home screen inside the ExtremeAppPlayer guest.
 *
 * Shows every launchable game/app installed in Android as an icon grid.
 * Tapping one starts it immediately - this is what the player boots into
 * instead of the stock Android launcher.
 *
 * Plain platform APIs only (no appcompat / no generated R references),
 * so tools/make packaging stays a simple javac + aapt2 + d8 pipeline.
 */
public class MainActivity extends Activity {

    private static final int BG = 0xFF0B0E14;
    private static final int ACCENT = 0xFFFF9100;

    private PackageManager pm;
    private List<ResolveInfo> apps;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        pm = getPackageManager();
        apps = loadLaunchableApps();

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);

        TextView header = new TextView(this);
        header.setText("⚡ ExtremeAppPlayer  •  Game Center");
        header.setTextColor(ACCENT);
        header.setTextSize(TypedValue.COMPLEX_UNIT_SP, 20);
        header.setPadding(dp(16), dp(18), dp(16), dp(10));
        root.addView(header);

        TextView sub = new TextView(this);
        sub.setText("Pick a game to play");
        sub.setTextColor(Color.parseColor("#8B96AD"));
        sub.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        sub.setPadding(dp(16), 0, dp(16), dp(12));
        root.addView(sub);

        GridView grid = new GridView(this);
        grid.setNumColumns(4);
        grid.setPadding(dp(10), dp(6), dp(10), dp(10));
        grid.setHorizontalSpacing(dp(8));
        grid.setVerticalSpacing(dp(12));
        grid.setBackgroundColor(BG);
        grid.setAdapter(new AppAdapter());
        grid.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                ResolveInfo info = apps.get(position);
                Intent launch = pm.getLaunchIntentForPackage(info.activityInfo.packageName);
                if (launch != null) {
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(launch);
                }
            }
        });
        root.addView(grid, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(root);
    }

    private List<ResolveInfo> loadLaunchableApps() {
        Intent intent = new Intent(Intent.ACTION_MAIN);
        intent.addCategory(Intent.CATEGORY_LAUNCHER);
        List<ResolveInfo> found = pm.queryIntentActivities(intent, 0);
        List<ResolveInfo> result = new ArrayList<ResolveInfo>();
        String ownPackage = getPackageName();
        for (ResolveInfo info : found) {
            String pkg = info.activityInfo.packageName;
            if (!pkg.equals(ownPackage)) {
                result.add(info);
            }
        }
        final PackageManager manager = pm;
        Collections.sort(result, new Comparator<ResolveInfo>() {
            @Override
            public int compare(ResolveInfo a, ResolveInfo b) {
                String la = String.valueOf(a.loadLabel(manager));
                String lb = String.valueOf(b.loadLabel(manager));
                return la.compareToIgnoreCase(lb);
            }
        });
        return result;
    }

    private int dp(float value) {
        return (int) TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, getResources().getDisplayMetrics());
    }

    private class AppAdapter extends BaseAdapter {

        @Override
        public int getCount() {
            return apps.size();
        }

        @Override
        public Object getItem(int position) {
            return apps.get(position);
        }

        @Override
        public long getItemId(int position) {
            return position;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            LinearLayout cell;
            ImageView icon;
            TextView label;

            if (convertView instanceof LinearLayout && convertView.getChildCount() == 2) {
                cell = (LinearLayout) convertView;
                icon = (ImageView) cell.getChildAt(0);
                label = (TextView) cell.getChildAt(1);
            } else {
                cell = new LinearLayout(MainActivity.this);
                cell.setOrientation(LinearLayout.VERTICAL);
                cell.setGravity(Gravity.CENTER_HORIZONTAL);
                int pad = dp(8);
                cell.setPadding(pad, pad, pad, pad);

                icon = new ImageView(MainActivity.this);
                int iconSize = dp(56);
                icon.setLayoutParams(new LinearLayout.LayoutParams(iconSize, iconSize));

                label = new TextView(MainActivity.this);
                label.setTextColor(Color.WHITE);
                label.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
                label.setGravity(Gravity.CENTER);
                label.setMaxLines(2);
                LinearLayout.LayoutParams labelParams = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT);
                labelParams.topMargin = dp(6);
                label.setLayoutParams(labelParams);

                cell.addView(icon);
                cell.addView(label);
            }

            ResolveInfo info = apps.get(position);
            icon.setImageDrawable(info.loadIcon(pm));
            label.setText(info.loadLabel(pm));
            return cell;
        }
    }
}
