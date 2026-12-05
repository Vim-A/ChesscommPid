package com.pel.chessoverlay;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.view.View;

/** Transparent, non-interactive overlay that draws the single best move. */
public final class ArrowView extends View {
    private static final int BEST_COLOR = 0xFF22C55E;
    private static final int OUTLINE_COLOR = 0x99000000;

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint outline = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path arrow = new Path();
    private final RectF rect = new RectF();
    private final SharedPreferences prefs;

    public ArrowView(Context context) {
        super(context);
        setLayerType(View.LAYER_TYPE_SOFTWARE, null);
        prefs = context.getSharedPreferences("training", Context.MODE_PRIVATE);
        setBackgroundColor(Color.TRANSPARENT);
        fill.setStyle(Paint.Style.FILL);
        outline.setStyle(Paint.Style.STROKE);
        outline.setStrokeJoin(Paint.Join.ROUND);
        outline.setColor(OUTLINE_COLOR);
        text.setTextAlign(Paint.Align.CENTER);
        text.setTypeface(Typeface.create("sans-serif-medium", Typeface.BOLD));
        text.setColor(Color.WHITE);
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        float x = prefs.getInt("x", 0);
        float y = prefs.getInt("y", 250);
        float size = prefs.getInt("size", 400);
        if (size < 80) return;
        boolean blackBottom = prefs.getBoolean("blackBottom", false);
        float cell = size / 8f;

        if (prefs.getBoolean("debugCoordinates", false)) drawDebugGrid(canvas, x, y, size);

        String fen = prefs.getString("fen", "");
        if (fen.isEmpty() || !fen.equals(prefs.getString("analysisId", ""))) return;
        String move = prefs.getString("best", "");
        if (move == null || !move.matches("[a-h][1-8][a-h][1-8][qrbn]?")) return;

        float x1 = x + (file(move.charAt(0), blackBottom) + .5f) * cell;
        float y1 = y + (rank(move.charAt(1), blackBottom) + .5f) * cell;
        float x2 = x + (file(move.charAt(2), blackBottom) + .5f) * cell;
        float y2 = y + (rank(move.charAt(3), blackBottom) + .5f) * cell;

        drawSquareTint(canvas, x1, y1, cell);
        drawSquareTint(canvas, x2, y2, cell);
        drawArrow(canvas, x1, y1, x2, y2, cell);
        drawScore(canvas, x1, y1, x2, y2, cell, prefs.getString("bestScore", ""));
    }

    /** Soft tint on origin and destination squares, like Chess.com's own hints. */
    private void drawSquareTint(Canvas c, float cx, float cy, float cell) {
        float half = cell / 2f;
        fill.setColor((BEST_COLOR & 0x00FFFFFF) | 0x40000000);
        c.drawRect(cx - half, cy - half, cx + half, cy + half, fill);
    }

    /** One closed shape (shaft + head) so the outline has no seams. */
    private void drawArrow(Canvas c, float x1, float y1, float x2, float y2, float cell) {
        float dx = x2 - x1, dy = y2 - y1;
        float length = (float) Math.hypot(dx, dy);
        if (length < 1f) return;
        float ux = dx / length, uy = dy / length;
        float px = -uy, py = ux;

        float shaft = cell * .11f;
        float headWidth = cell * .30f;
        float headLength = Math.min(cell * .42f, length * .6f);
        float startInset = cell * .22f;
        float endInset = cell * .12f;

        float sx = x1 + ux * startInset, sy = y1 + uy * startInset;
        float tx = x2 - ux * endInset, ty = y2 - uy * endInset;
        float nx = tx - ux * headLength, ny = ty - uy * headLength;

        arrow.reset();
        arrow.moveTo(sx + px * shaft, sy + py * shaft);
        arrow.lineTo(nx + px * shaft, ny + py * shaft);
        arrow.lineTo(nx + px * headWidth, ny + py * headWidth);
        arrow.lineTo(tx, ty);
        arrow.lineTo(nx - px * headWidth, ny - py * headWidth);
        arrow.lineTo(nx - px * shaft, ny - py * shaft);
        arrow.lineTo(sx - px * shaft, sy - py * shaft);
        arrow.close();

        outline.setStrokeWidth(Math.max(2f, cell * .05f));
        c.drawPath(arrow, outline);
        fill.setColor((BEST_COLOR & 0x00FFFFFF) | 0xE6000000);
        c.drawPath(arrow, fill);
    }

    /** Small pill at the origin end of the arrow, away from the destination piece. */
    private void drawScore(Canvas c, float x1, float y1, float x2, float y2,
                           float cell, String score) {
        if (score == null || score.isEmpty()) return;
        text.setTextSize(Math.max(11f, cell * .22f));
        float textWidth = text.measureText(score);
        float padX = cell * .10f, padY = cell * .06f;
        float height = text.getTextSize() + padY * 2f;
        float width = textWidth + padX * 2f;

        float dx = x2 - x1, dy = y2 - y1;
        float length = (float) Math.max(1.0, Math.hypot(dx, dy));
        float cx = x1 - dx / length * cell * .05f;
        float cy = y1 - cell * .5f + height / 2f + cell * .04f;

        rect.set(cx - width / 2f, cy - height / 2f, cx + width / 2f, cy + height / 2f);
        fill.setColor(0xE6111827);
        c.drawRoundRect(rect, height / 2f, height / 2f, fill);
        Paint.FontMetrics metrics = text.getFontMetrics();
        c.drawText(score, cx, cy - (metrics.ascent + metrics.descent) / 2f, text);
    }

    private void drawDebugGrid(Canvas c, float x, float y, float size) {
        outline.setStrokeWidth(1f);
        outline.setColor(0x6688FFFF);
        c.drawRect(x, y, x + size, y + size, outline);
        float cell = size / 8f;
        for (int i = 1; i < 8; i++) {
            c.drawLine(x + i * cell, y, x + i * cell, y + size, outline);
            c.drawLine(x, y + i * cell, x + size, y + i * cell, outline);
        }
        outline.setColor(OUTLINE_COLOR);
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
