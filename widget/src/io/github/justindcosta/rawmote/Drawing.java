package io.github.justindcosta.rawmote;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Color;
import android.net.Uri;
import android.text.format.DateFormat;
import android.util.SizeF;
import android.view.View;
import android.widget.RemoteViews;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;
import org.json.JSONObject;

/** Turns what the server says about a computer into views, and gives every button something to do. */
final class Drawing {
    private static final int FLAGS = PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT;
    private static final int FAINT = 80; // of 255

    private final Context context;
    private final Server server;
    private final JSONObject computer;
    private final String id;
    private final String name;
    private final String text;
    private final boolean on;
    private final boolean busy;

    /**
     * @param computer null if there is none to show yet
     * @param note shown in place of its state. If it ends in three dots, something is on its way.
     */
    Drawing(Context context, Server server, JSONObject computer, String note) {
        this.context = context;
        this.server = server;
        this.computer = server.isKnown() ? computer : null;
        String nothing = context.getString(server.isKnown() ? server.lastHeard() > 0 ? R.string.no_computer : R.string.waiting : R.string.unconnected);
        JSONObject facts = this.computer == null ? new JSONObject() : computer;
        id = facts.optString("id");
        name = facts.optString("name", context.getString(R.string.widget));
        text = note != null ? note : facts.optString("text", nothing);
        on = facts.optBoolean("on");
        busy = facts.optBoolean("busy") || note != null && note.endsWith("…");
    }

    /** Several arrangements at once. The home screen picks the largest that fits. */
    RemoteViews views() {
        Map<SizeF, RemoteViews> sizes = new HashMap<>();
        sizes.put(new SizeF(110, 40), arrange(R.layout.bar, power()));
        sizes.put(new SizeF(220, 40), arrange(R.layout.bar, power(), plug()));
        sizes.put(new SizeF(110, 132), arrange(R.layout.tile, power()));
        sizes.put(new SizeF(128, 132), arrange(R.layout.tile, power(), plug()));
        sizes.put(new SizeF(240, 132), arrange(R.layout.tile, power(), sleep(), lock(), plug()));
        return new RemoteViews(sizes);
    }

    private RemoteViews arrange(int layout, RemoteViews... buttons) {
        RemoteViews views = new RemoteViews(context.getPackageName(), layout);
        views.setTextViewText(R.id.name, name);
        views.setTextViewText(R.id.text, text);
        if (layout == R.layout.tile && computer != null) {
            String time = DateFormat.getTimeFormat(context).format(new Date(server.lastHeard()));
            views.setTextViewText(R.id.heard, context.getString(R.string.heard, time));
        }
        Intent start = new Intent(context, Start.class);
        views.setOnClickPendingIntent(android.R.id.background, server.isKnown() ? app("") : PendingIntent.getActivity(context, 0, start, FLAGS));
        views.removeAllViews(R.id.buttons);
        for (RemoteViews button : buttons) {
            if (button != null) views.addView(R.id.buttons, button);
        }
        return views;
    }

    // Buttons ----------------------------------------------------------------------

    private RemoteViews power() {
        if (computer == null) return null;
        PendingIntent tap = busy ? null : on ? question() : tap("up", R.string.turning_on);
        RemoteViews button = button(R.drawable.power, on ? R.string.turn_off : R.string.turn_on, tap);
        if (on) light(button, colours());
        if (busy) {
            button.setViewVisibility(R.id.icon, View.GONE);
            button.setViewVisibility(on ? R.id.spinner_lit : R.id.spinner, View.VISIBLE);
        }
        return button;
    }

    private RemoteViews sleep() {
        if (computer == null || !computer.optBoolean("canSleep")) return null;
        return button(R.drawable.moon, R.string.sleep_it, on && !busy ? tap("sleep", R.string.going_to_sleep) : null);
    }

    private RemoteViews lock() {
        if (computer == null) return null;
        // Only the app itself can ask for a fingerprint.
        if (computer.optBoolean("canUnlock")) return button(R.drawable.fingerprint, R.string.unlock_it, app("do/unlock/" + id));
        return button(R.drawable.lock, R.string.lock_it, computer.optBoolean("canLock") && !busy ? tap("lock", R.string.locking) : null);
    }

    private RemoteViews plug() {
        if (computer == null || computer.isNull("plug")) return null;
        boolean plugged = computer.optBoolean("plug");
        PendingIntent tap = plugged ? tap("plug-off", R.string.plug_goes_off) : tap("plug-on", R.string.plug_goes_on);
        RemoteViews button = button(R.drawable.plug, plugged ? R.string.plug_off : R.string.plug_on, tap);
        int orange = context.getColor(R.color.plug);
        if (plugged) light(button, orange, orange, Color.WHITE, Color.WHITE);
        return button;
    }

    /** @param tap what it does, or null if there is nothing for it to do at the moment */
    private RemoteViews button(int icon, int description, PendingIntent tap) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.button);
        views.setImageViewResource(R.id.icon, icon);
        views.setContentDescription(R.id.button, context.getString(description, name));
        if (tap == null) views.setInt(R.id.icon, "setImageAlpha", FAINT);
        else views.setOnClickPendingIntent(R.id.button, tap);
        return views;
    }

    /** @param colours of the button and of the icon on it, each for light and for dark surroundings */
    private static void light(RemoteViews button, int... colours) {
        button.setColorInt(R.id.circle, "setColorFilter", colours[0], colours[1]);
        button.setColorInt(R.id.icon, "setColorFilter", colours[2], colours[3]);
    }

    /** The colour that was chosen in the app on this phone. */
    private int[] colours() {
        int blue = context.getColor(R.color.tint);
        int[] colours = {blue, blue, Color.WHITE, Color.WHITE};
        String[] chosen = server.colours.split(",");
        try {
            for (int i = 0; chosen.length == colours.length && i < colours.length; i++) colours[i] = Color.parseColor("#" + chosen[i]);
        } catch (IllegalArgumentException notAColour) {
            // Then the rest stays as it is.
        }
        return colours;
    }

    // What a tap leads to ------------------------------------------------------------

    private PendingIntent tap(String button, int meanwhile) {
        return PendingIntent.getBroadcast(context, 0, Widget.tap(context, id, button, context.getString(meanwhile)), FLAGS);
    }

    private PendingIntent question() {
        Intent intent = new Intent(context, TurnOff.class)
                .setData(Uri.fromParts("rawmote", id, null))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK)
                .putExtra("name", name)
                .putExtra("canSleep", computer.optBoolean("canSleep"))
                .putExtra("locked", computer.optBoolean("locked"));
        return PendingIntent.getActivity(context, 0, intent, FLAGS);
    }

    /** Opens Rawmote itself, as the app it was installed as or else in the browser. */
    private PendingIntent app(String page) {
        Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(server.address + "/#/" + page))
                .addCategory(Intent.CATEGORY_BROWSABLE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        for (ResolveInfo found : context.getPackageManager().queryIntentActivities(intent, PackageManager.MATCH_ALL)) {
            if (found.activityInfo.packageName.startsWith("org.chromium.webapk.")) intent.setPackage(found.activityInfo.packageName);
        }
        return PendingIntent.getActivity(context, 0, intent, FLAGS);
    }
}
