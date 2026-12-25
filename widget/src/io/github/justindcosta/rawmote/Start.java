package io.github.justindcosta.rawmote;

import android.app.Activity;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.TextView;
import java.io.IOException;

/** The only page of this app: connects the widget with the server and puts it on the home screen. */
public final class Start extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.start);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        show();
    }

    private void show() {
        Server server = new Server(this);
        if (getIntent().getData() != null) {
            Server offered = new Server(this, getIntent().getData());
            // Any website can open this page, so nothing happens before somebody has read where it leads.
            if (offered.isKnown()) say(getString(R.string.connect_text, offered.name()), R.string.connect, () -> connect(offered));
            else say(getString(R.string.start_text), 0, null);
        } else if (!server.isKnown()) {
            say(getString(R.string.start_text), 0, null);
        } else if (Widget.placed(this).length == 0 && widgets().isRequestPinAppWidgetSupported()) {
            say(getString(R.string.add_text), R.string.add, () -> widgets().requestPinAppWidget(new ComponentName(this, Widget.class), null, null));
        } else {
            say(getString(R.string.connected_text, server.name()), 0, null);
        }
    }

    private void connect(Server server) {
        say(getString(R.string.connecting), 0, null);
        new Thread(() -> {
            try {
                server.look();
                server.keep();
                Widget.draw(this, null, null);
                setIntent(new Intent());
                runOnUiThread(this::show);
            } catch (IOException error) {
                runOnUiThread(() -> say(Widget.explain(error), R.string.again, () -> connect(server)));
            }
        }).start();
    }

    private AppWidgetManager widgets() {
        return getSystemService(AppWidgetManager.class);
    }

    private void say(String text, int label, Runnable action) {
        ((TextView) findViewById(R.id.text)).setText(text);
        Button button = findViewById(R.id.action);
        button.setVisibility(action == null ? View.GONE : View.VISIBLE);
        if (action == null) return;
        button.setText(label);
        button.setOnClickListener(pressed -> action.run());
    }
}
