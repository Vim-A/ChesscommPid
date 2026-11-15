package com.pel.chessoverlay;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/** Conservative pattern matching. Results are candidates, NOT verified game moves. */
public final class ChessNotation {
    private ChessNotation() {}
    private static final Pattern UCI = Pattern.compile("[a-h][1-8][a-h][1-8][qrbn]?");
    private static final Pattern SAN = Pattern.compile(
            "(?:O-O(?:-O)?|0-0(?:-0)?|[KQRBN](?:[a-h]|[1-8])?x?[a-h][1-8]|[a-h]x[a-h][1-8]|[a-h][1-8])(?:=[QRBN])?[+#]?");
    private static final Pattern MOVE_NUMBER = Pattern.compile("(?:^|\\s)\\d+\\.{1,3}");
    private static final Pattern COORDINATE = Pattern.compile("[a-h][1-8]");

    public static List<String> extract(String original) {
        if (original == null) return Collections.emptyList();
        String text = original.trim();
        if (text.isEmpty() || text.length() > 512) return Collections.emptyList();
        // Prefer annotations that resemble a move list, move announcement or a single notation.
        boolean numbered = MOVE_NUMBER.matcher(" " + text).find();
        boolean announcement = text.toLowerCase(Locale.ROOT).matches(
                "^(?:move|last move|played|white played|black played|langkah)\\s*[:\\-]?\\s*.*");
        String content = text.replaceAll("\\d+\\.{1,3}", " ")
                .replaceAll("(?i)^(move|last move|played|white played|black played|langkah)\\s*[:\\-]?", " ")
                .trim();
        if (content.isEmpty()) return Collections.emptyList();
        String[] bits = content.split("\\s+");
        if (!numbered && !announcement && bits.length > 1) {
            // A string of separated notations may be a move list without numbers.
            if (bits.length > 40) return Collections.emptyList();
            int good = 0;
            for (String b: bits) if (isMove(strip(b))) good++;
            if (good != bits.length || good < 2) return Collections.emptyList();
        }
        ArrayList<String> result = new ArrayList<>();
        for (String raw : bits) {
            String candidate = strip(raw);
            if (isMove(candidate) && result.size() < 40) {
                result.add(candidate);
            }
        }
        // A standalone square, e.g. "e4", can also be a UI coordinate.
        // It is intentionally only called a candidate, never a confirmed move.
        return result;
    }

    private static String strip(String s) {
        return s.replaceAll("^[\\[({]+|[\\])},;!?]+$", "")
                .replaceAll("[!?]+$", "");
    }

    private static boolean isMove(String s) {
        if (COORDINATE.matcher(s).matches()) return true;
        return UCI.matcher(s).matches() || SAN.matcher(s).matches();
    }
}
