package io.github.justindcosta.rawmote;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import java.util.ArrayList;
import java.util.List;

/** Asks how to turn a computer off, so that one wrong tap does not do it. */
public final class TurnOff extends Activity {
    private enum Way {
        SLEEP("sleep", R.string.sleep, R.string.going_to_sleep),
        SHUT_DOWN("shutdown", R.string.shut_down, R.string.shutting_down),
        RESTART("restart", R.string.restart, R.string.restarting);

        final String button;
        final int label;
        final int meanwhile;

        Way(String button, int label, int meanwhile) {
            this.button = button;
            this.label = label;
            this.meanwhile = meanwhile;
        }
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        List<Way> ways = new ArrayList<>();
        List<String> labels = new ArrayList<>();
        for (Way way : Way.values()) {
            if (way == Way.SLEEP && !getIntent().getBooleanExtra("canSleep", true)) continue;
            ways.add(way);
            labels.add(getString(way.label));
        }
        new AlertDialog.Builder(this)
                .setTitle(getIntent().getStringExtra("name"))
                .setItems(labels.toArray(new String[0]), (dialog, chosen) -> choose(ways.get(chosen)))
                .setNegativeButton(R.string.cancel, (dialog, which) -> finish())
                .setOnCancelListener(dialog -> finish())
                .show();
    }

    private void choose(Way way) {
        // Behind the lock screen, programs cannot ask what to do with unsaved work, so Windows only goes down by force.
        if (way == Way.SLEEP || !getIntent().getBooleanExtra("locked", false)) {
            send(way, false);
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(getString(R.string.locked_title, getIntent().getStringExtra("name")))
                .setMessage(R.string.locked_text)
                .setPositiveButton(way.label, (dialog, which) -> send(way, true))
                .setNegativeButton(R.string.cancel, (dialog, which) -> finish())
                .setOnCancelListener(dialog -> finish())
                .show();
    }

    private void send(Way way, boolean force) {
        String computer = getIntent().getData().getSchemeSpecificPart();
        sendBroadcast(Widget.tap(this, computer, way.button, getString(way.meanwhile)).putExtra("force", force));
        finish();
    }
}
