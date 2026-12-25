package io.github.justindcosta.rawmote;

import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import java.io.IOException;
import java.util.Arrays;
import org.json.JSONArray;
import org.json.JSONObject;

/** The widget as Android knows it. Passes taps on to the server and shows what comes back. */
public final class Widget extends AppWidgetProvider {
    private static final String TAP = "io.github.justindcosta.rawmote.TAP";
    private static final int TAP_MS = 9000; // Android stops whoever takes longer than ten seconds.
    private static final int READING_SECONDS = 20;

    /** A tap on a button, with what to show until the answer is there. */
    static Intent tap(Context context, String computer, String button, String meanwhile) {
        // Android tells two of these apart by their address only, not by what else is in them.
        return new Intent(TAP, Uri.fromParts("rawmote", computer, button), context, Widget.class)
                .addFlags(Intent.FLAG_RECEIVER_FOREGROUND)
                .putExtra("meanwhile", meanwhile);
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        draw(context, null, null);
        Refresh.regularly(context);
        Refresh.in(context, 0);
    }

    @Override
    public void onDisabled(Context context) {
        Refresh.stop(context);
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (!TAP.equals(intent.getAction())) {
            super.onReceive(context, intent);
            return;
        }
        PendingResult result = goAsync();
        Thread sending = new Thread(() -> send(context, intent));
        sending.start();
        new Thread(() -> {
            try {
                sending.join(TAP_MS);
            } catch (InterruptedException over) {
                // Then this is the end of it.
            }
            result.finish();
        }).start();
    }

    private static void send(Context context, Intent tap) {
        String computer = tap.getData().getSchemeSpecificPart();
        Refresh.pause(context);
        draw(context, tap.getStringExtra("meanwhile"), computer);
        try {
            JSONObject answer = new Server(context).tap(computer, tap.getData().getFragment(), tap.getBooleanExtra("force", false));
            draw(context, null, null);
            Refresh.in(context, answer.optInt("lookAgain"));
        } catch (IOException error) {
            draw(context, explain(error), computer);
            Refresh.in(context, READING_SECONDS);
        }
    }

    static String explain(IOException error) {
        return error instanceof Server.Refused ? error.getMessage() : "Is Tailscale on?";
    }

    /** @param note shown in place of the state, on the widget of one computer or on all if `only` is null */
    static void draw(Context context, String note, String only) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        Server server = new Server(context);
        JSONArray computers = server.lastAnswer().optJSONArray("computers");
        int[] ids = placed(context);
        Arrays.sort(ids);
        for (int place = 0; place < ids.length; place++) {
            // The second widget shows the second computer.
            boolean any = computers != null && computers.length() > 0;
            JSONObject computer = any ? computers.optJSONObject(place % computers.length()) : null;
            boolean meant = only == null || computer != null && only.equals(computer.optString("id"));
            manager.updateAppWidget(ids[place], new Drawing(context, server, computer, meant ? note : null).views());
        }
    }

    static int[] placed(Context context) {
        return AppWidgetManager.getInstance(context).getAppWidgetIds(new ComponentName(context, Widget.class));
    }
}
