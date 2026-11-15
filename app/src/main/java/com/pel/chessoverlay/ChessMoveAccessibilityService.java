package com.pel.chessoverlay;

import android.accessibilityservice.AccessibilityService;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;

/**
 * Local-only, opt-in inspection of Chess.com accessible TEXT and CONTENT DESCRIPTIONS.
 * It never reads pixels, taps controls, or accesses other applications.
 * IMPORTANT: Candidates cannot be trusted as confirmed moves without game-state validation.
 */
public final class ChessMoveAccessibilityService extends AccessibilityService {
    private static final String TARGET = "com.chess";
    private static final int MAX_NODES = 500;
    private long lastScanMs = 0;
    private String lastStatus = "";
    private SharedPreferences prefs;

    @Override public void onServiceConnected() {
        super.onServiceConnected();
        prefs = getSharedPreferences("training", MODE_PRIVATE);
        publish("a11y_connected");
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getPackageName() == null ||
                !TARGET.contentEquals(event.getPackageName())) return;
        if (prefs == null) prefs = getSharedPreferences("training", MODE_PRIVATE);
        if (!"accessibility".equals(prefs.getString("mode", "training"))) return;
        long now = SystemClock.elapsedRealtime();
        if (now - lastScanMs < 350) return;
        lastScanMs = now;

        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null || root.getPackageName() == null ||
                !TARGET.contentEquals(root.getPackageName())) {
            publish("a11y_no_accessible_tree");
            return;
        }
        // Read only chess-looking strings. No storage of entire page, names or chat.
        LinkedHashSet<String> candidates = new LinkedHashSet<>();
        ArrayDeque<AccessibilityNodeInfo> q = new ArrayDeque<>();
        q.add(root);
        int nodes = 0;
        while (!q.isEmpty() && nodes++ < MAX_NODES) {
            AccessibilityNodeInfo node = q.removeFirst();
            if (!node.isPassword() && !node.isEditable()) {
                add(candidates, node.getText());
                add(candidates, node.getContentDescription());
            }
            for (int i=0; i<node.getChildCount(); i++) {
                AccessibilityNodeInfo child = node.getChild(i);
                if (child != null) q.addLast(child);
            }
        }
        if (candidates.isEmpty()) {
            publish("a11y_no_move_text");
        } else {
            ArrayList<String> found = new ArrayList<>(candidates);
            String last = found.get(found.size()-1);
            publish("a11y_candidate_" + last + "_count_" + found.size());
            prefs.edit().putString("a11yCandidate", last)
                    .putInt("a11yCandidateCount", found.size()).apply();
        }
    }

    private static void add(LinkedHashSet<String> out, CharSequence value) {
        if (value == null) return;
        List<String> matches = ChessNotation.extract(value.toString());
        for (String s : matches) {
            if (out.size() >= 60) return;
            out.add(s);
        }
    }

    private void publish(String status) {
        if (status.equals(lastStatus)) return;
        lastStatus = status;
        if (prefs == null) prefs = getSharedPreferences("training", MODE_PRIVATE);
        prefs.edit().putString("scanStatus", status)
                // Never display stale engine arrows while text-only detector runs.
                .remove("best").remove("mid").remove("worst").apply();
        OverlayService.refresh();
    }

    @Override public void onInterrupt() { publish("a11y_interrupted"); }
    @Override public void onDestroy() {
        publish("a11y_disconnected");
        super.onDestroy();
    }
}
