package io.github.justindcosta.rawmote;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONException;
import org.json.JSONObject;

/** The server at home: where it is, what it said last, and how to talk to it. */
final class Server {
    private static final int CONNECT_MS = 4000;
    private static final int ANSWER_MS = 5000;

    /** The server is there, but it did not do what it was asked. The message is fit to be shown. */
    static final class Refused extends IOException {
        Refused(String message) {
            super(message);
        }
    }

    final String address;
    /** Of a lit button and of the icon on it, each for light and for dark surroundings. */
    final String colours;
    private final String key;
    private final SharedPreferences kept;

    /** The server this phone is connected with. */
    Server(Context context) {
        kept = context.getSharedPreferences("server", Context.MODE_PRIVATE);
        address = kept.getString("address", "");
        colours = kept.getString("colours", "");
        key = kept.getString("key", "");
    }

    /** The server a link leads to. */
    Server(Context context, Uri link) {
        kept = context.getSharedPreferences("server", Context.MODE_PRIVATE);
        address = "" + link.getQueryParameter("server");
        colours = "" + link.getQueryParameter("colours");
        key = "" + link.getQueryParameter("key");
    }

    void keep() {
        kept.edit().putString("address", address).putString("colours", colours).putString("key", key).apply();
    }

    boolean isKnown() {
        return address.startsWith("https://");
    }

    String name() {
        return Uri.parse(address).getAuthority();
    }

    /** What the server said last. Empty if it has not said anything yet. */
    JSONObject lastAnswer() {
        try {
            return new JSONObject(kept.getString("answer", "{}"));
        } catch (JSONException damaged) {
            return new JSONObject();
        }
    }

    long lastHeard() {
        return kept.getLong("heard", 0);
    }

    JSONObject look() throws IOException {
        return ask("GET", "state", null);
    }

    JSONObject tap(String computer, String button, boolean force) throws IOException {
        try {
            return ask("POST", "tap", new JSONObject().put("computer", computer).put("button", button).put("force", force));
        } catch (JSONException impossible) {
            throw new IOException(impossible);
        }
    }

    private JSONObject ask(String method, String what, JSONObject body) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(address + "/api/widget/" + what).openConnection();
        try {
            connection.setConnectTimeout(CONNECT_MS);
            connection.setReadTimeout(ANSWER_MS);
            connection.setInstanceFollowRedirects(false);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Authorization", "Bearer " + key);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setDoOutput(body != null);
            connection.connect();
            return exchange(connection, body);
        } finally {
            connection.disconnect();
        }
    }

    private JSONObject exchange(HttpURLConnection connection, JSONObject body) throws IOException {
        try {
            if (body != null) {
                try (OutputStream out = connection.getOutputStream()) {
                    out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
            }
            boolean done = connection.getResponseCode() == HttpURLConnection.HTTP_OK;
            String text = read(done ? connection.getInputStream() : connection.getErrorStream());
            JSONObject answer = new JSONObject(text);
            if (!done) throw new Refused(answer.getString("detail"));
            kept.edit().putString("answer", text).putLong("heard", System.currentTimeMillis()).apply();
            return answer;
        } catch (SocketTimeoutException error) {
            throw new Refused("Waiting for an answer…");
        } catch (JSONException error) {
            throw new Refused("The server gave no sensible answer.");
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        try (InputStream from = in) {
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            byte[] part = new byte[8192];
            for (int length; (length = from.read(part)) > 0; ) all.write(part, 0, length);
            return new String(all.toByteArray(), StandardCharsets.UTF_8);
        }
    }
}
