package io.github.justindcosta.rawmote;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.PersistableBundle;
import java.io.IOException;

/**
 * Asks the server how things are: every now and then, and after each tap until nothing is going on any more.
 * The jobs do not say that they need a network. Android would hold them back in homes that block its connection test.
 */
public final class Refresh extends JobService {
    private static final int REGULAR = 1;
    private static final int SOON = 2;
    private static final long EVERY = 15 * 60_000; // Android allows no less.
    private static final long PATIENCE = 4 * 60_000;
    private static final int TRY_AGAIN = 8; // seconds

    private Thread regular;
    private Thread soon;

    static void regularly(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler.getPendingJob(REGULAR) == null) scheduler.schedule(job(context, REGULAR).setPeriodic(EVERY).build());
    }

    /** Looks after a number of seconds. Takes the place of a look that was planned before. */
    static void in(Context context, int seconds) {
        PersistableBundle wait = new PersistableBundle();
        wait.putInt("seconds", seconds);
        context.getSystemService(JobScheduler.class).schedule(job(context, SOON).setExpedited(true).setExtras(wait).build());
    }

    static void pause(Context context) {
        context.getSystemService(JobScheduler.class).cancel(SOON);
    }

    static void stop(Context context) {
        context.getSystemService(JobScheduler.class).cancelAll();
    }

    private static JobInfo.Builder job(Context context, int id) {
        return new JobInfo.Builder(id, new ComponentName(context, Refresh.class));
    }

    @Override
    public boolean onStartJob(JobParameters parameters) {
        boolean waitedFor = parameters.getJobId() == SOON;
        Thread work = new Thread(() -> {
            try {
                follow(parameters.getExtras().getInt("seconds"), waitedFor);
            } catch (InterruptedException overtaken) {
                // Whoever interrupts has something newer to show.
            }
            jobFinished(parameters, false);
        });
        if (waitedFor) soon = work;
        else regular = work;
        work.start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters parameters) {
        Thread work = parameters.getJobId() == SOON ? soon : regular;
        if (work != null) work.interrupt();
        return false;
    }

    /** @param waitedFor whether somebody has just tapped and wants to know. Otherwise a look that fails changes nothing. */
    private void follow(int seconds, boolean waitedFor) throws InterruptedException {
        Server server = new Server(this);
        long end = System.currentTimeMillis() + PATIENCE;
        do {
            Thread.sleep(seconds * 1000L);
            if (!server.isKnown()) return;
            String problem = null;
            try {
                seconds = server.look().optInt("lookAgain");
            } catch (Server.Refused error) {
                problem = error.getMessage();
                seconds = 0;
            } catch (IOException error) {
                if (!waitedFor) return;
                problem = Widget.explain(error);
                seconds = TRY_AGAIN;
            }
            if (Thread.interrupted()) return;
            Widget.draw(this, problem, null);
        } while (seconds > 0 && System.currentTimeMillis() < end);
    }
}
