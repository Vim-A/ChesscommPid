package com.pel.chessoverlay;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.view.View;

/** Transparent, non-interactive arrows drawn over the original Chess.com app. */
public final class ArrowView extends View {
    private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final SharedPreferences prefs;
    private static final String[] LABELS = {"BEST", "ALT 1", "ALT 2"};
    private static final String[] KEYS = {"best", "mid", "worst"};
    private static final int[] COLORS = {0xFF22E57A, 0xFFFFC247, 0xFFFF5264};

    public ArrowView(Context context) {
        super(context);
        setLayerType(View.LAYER_TYPE_SOFTWARE, null);
        prefs = context.getSharedPreferences("training", Context.MODE_PRIVATE);
        setBackgroundColor(Color.TRANSPARENT);
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float x = prefs.getInt("x", 0);
        float y = prefs.getInt("y", 250);
        float width = prefs.getInt("size", 400);
        float height = prefs.getInt("boardHeight", (int) width);
        if (width < 80 || height < 80) return;
        boolean blackBottom = prefs.getBoolean("blackBottom", false);
        boolean debug = prefs.getBoolean("debugCoordinates", false);
        if (prefs.getBoolean("border", false) || debug) {
            p.setStyle(Paint.Style.STROKE);
            p.setStrokeWidth(3);
            p.setColor(0xFF00BBD4);
            canvas.drawRect(x, y, x + width, y + height, p);
        }
        if (debug) drawGrid(canvas, x, y, width, height);
        String activeFen = prefs.getString("fen", "");
        String analysisId = prefs.getString("analysisId", "");
        if (activeFen.isEmpty() || !activeFen.equals(analysisId)) return;
        String[] moves = {
            prefs.getString(KEYS[0], ""),
            prefs.getString(KEYS[1], ""),
            prefs.getString(KEYS[2], "")
        };
        boolean useDotMarkers = prefs.getBoolean("useDotMarkers", false);
        for (int i = moves.length - 1; i >= 0; i--) {
            if (moves[i] != null && moves[i].matches("[a-h][1-8][a-h][1-8][qrbn]?")) {
                String score = prefs.getString(KEYS[i] + "Score", "");
                if (useDotMarkers) {
                    drawDottedPath(canvas, x, y, width, height, moves[i], LABELS[i], score, COLORS[i], blackBottom, i);
                } else {
                    drawArrow(canvas, x, y, width, moves[i], LABELS[i], score, COLORS[i], blackBottom);
                }
            }
        }
    }

    private void drawDottedPath(Canvas c, float x, float y, float width, float height, String move,
                                String label, String score, int color, boolean blackBottom, int rankIndex) {
        float cellWidth = width / 8f;
        float cellHeight = height / 8f;
        float x1 = x + (file(move.charAt(0), blackBottom) + .5f) * cellWidth;
        float y1 = y + (rank(move.charAt(1), blackBottom) + .5f) * cellHeight;
        float x2 = x + (file(move.charAt(2), blackBottom) + .5f) * cellWidth;
        float y2 = y + (rank(move.charAt(3), blackBottom) + .5f) * cellHeight;
        float distance = (float) Math.hypot(x2 - x1, y2 - y1);
        float spacing = Math.max(6f, Math.min(cellWidth, cellHeight) * .15f);
        int segments = Math.max(1, (int) Math.ceil(distance / spacing));
        float radius = Math.max(2f, Math.min(cellWidth, cellHeight) * .045f);
        p.setStyle(Paint.Style.FILL);
        p.setColor((color & 0x00FFFFFF) | 0xCC000000);
        for (int i = 0; i <= segments; i++) {
            float t = (float) i / segments;
            float dotX = x1 + t * (x2 - x1);
            float dotY = y1 + t * (y2 - y1);
            c.drawCircle(dotX, dotY, i == segments ? radius * 1.3f : radius, p);
        }
        drawLabel(c, x2, y2, Math.min(cellWidth, cellHeight), label, score, color, rankIndex);
    }

    private void drawLabel(Canvas c, float cx, float cy, float cell, String label,
                           String score, int color, int rankIndex) {
        p.setTextAlign(Paint.Align.CENTER);
        p.setTypeface(android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.BOLD));
        p.setTextSize(Math.max(10, cell * .14f));
        String text = score.isEmpty() ? label : label + " (" + score + ")";
        float labelY = cy - Math.max(8f, cell * .12f) - rankIndex * Math.max(12f, cell * .16f);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(3);
        p.setColor(0xEE101820);
        c.drawText(text, cx, labelY, p);
        p.setStyle(Paint.Style.FILL);
        p.setColor(color);
        c.drawText(text, cx, labelY, p);
    }

    private void drawGrid(Canvas c, float x, float y, float width, float height) {
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(1f);
        p.setColor(0x6688FFFF);
        float cellWidth = width / 8f;
        float cellHeight = height / 8f;
        for (int row = 0; row < 8; row++) {
            for (int col = 0; col < 8; col++) {
                c.drawCircle(x + (col + .5f) * cellWidth, y + (row + .5f) * cellHeight, 2f, p);
            }
        }
    }

    private void drawArrow(Canvas c, float x, float y, float size, String m,
                           String label, String score, int color, boolean blackBottom) {
        float cell = size / 8f;
        float fx = file(m.charAt(0), blackBottom), tx = file(m.charAt(2), blackBottom);
        float fy = rank(m.charAt(1), blackBottom), ty = rank(m.charAt(3), blackBottom);
        float x1 = x + (fx + .5f) * cell, y1 = y + (fy + .5f) * cell;
        float x2 = x + (tx + .5f) * cell, y2 = y + (ty + .5f) * cell;
        float dx = x2 - x1, dy = y2 - y1;
        float dist = (float)Math.hypot(dx, dy);
        if (dist < 1) return;
        float ux = dx / dist, uy = dy / dist;
        float tipX = x2 - ux * cell * .10f, tipY = y2 - uy * cell * .10f;
        float neckX = tipX - ux * cell * .30f, neckY = tipY - uy * cell * .30f;
        float stroke = Math.max(4f, cell * .095f);
        p.setColor(color);
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeCap(Paint.Cap.ROUND);
        p.setStrokeJoin(Paint.Join.ROUND);
        p.setStrokeWidth(stroke);
        c.drawLine(x1, y1, neckX, neckY, p);
        float wing = cell * .15f;
        Path arrow = new Path();
        arrow.moveTo(tipX, tipY);
        arrow.lineTo(neckX - uy * wing, neckY + ux * wing);
        arrow.lineTo(neckX + uy * wing, neckY - ux * wing);
        arrow.close();
        p.setStyle(Paint.Style.FILL);
        c.drawPath(arrow, p);
        float txText = (x1 + neckX) / 2f, tyText = (y1 + neckY) / 2f;
        p.setTextAlign(Paint.Align.CENTER);
        p.setTypeface(android.graphics.Typeface.create("sans-serif", android.graphics.Typeface.BOLD));
        p.setTextSize(Math.max(11, cell * .17f));
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(3);
        p.setColor(0xFF171B24);
        String text = score.isEmpty() ? label : label + " " + score;
        c.drawText(text, txText, tyText - 7, p);
        p.setColor(color);
        p.setStyle(Paint.Style.FILL);
        c.drawText(text, txText, tyText - 7, p);
    }

    private int file(char f, boolean blackBottom) {
        int n = f - 'a';
        return blackBottom ? 7 - n : n;
    }
    private int rank(char r, boolean blackBottom) {
        int n = r - '1';
        return blackBottom ? n : 7 - n;
    }
}
