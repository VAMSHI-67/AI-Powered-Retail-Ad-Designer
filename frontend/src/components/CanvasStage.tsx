import React, { useEffect, useMemo, useRef, useState, useLayoutEffect } from 'react';
import { Stage, Layer, Rect, Image as KonvaImage, Text as KonvaText, Group, Circle } from 'react-konva';
import useImage from 'use-image';
import { LayoutLayer, LayoutSpec } from '../types';
import { useArcStore } from '../store';

const LayerRenderer: React.FC<{ layer: LayoutLayer; assets: Record<string, string | undefined> }> = ({ layer, assets }) => {
  const [img] = useImage(layer.type === 'image' ? assets[(layer as any).source] ?? '' : undefined, 'anonymous');
  const imageRef = useRef<any>(null);
  const shapeRef = useRef<any>(null);
  const textRef = useRef<any>(null);

  useEffect(() => {
    if (img && imageRef.current) {
      imageRef.current.cache();
      imageRef.current.getLayer()?.batchDraw();
    }
  }, [img]);

  if (layer.type === 'image' && layer.w && layer.h) {
    const isPackshot = (layer as any).source === 'packshot';
    return (
      <KonvaImage
        ref={imageRef}
        image={img as HTMLImageElement}
        x={layer.x}
        y={layer.y}
        width={layer.w}
        height={layer.h}
        listening={false}
        shadowEnabled={isPackshot}
        shadowColor={isPackshot ? 'rgba(0,0,0,0.35)' : undefined}
        shadowBlur={isPackshot ? 18 : undefined}
        shadowOffset={isPackshot ? { x: 0, y: 10 } : undefined}
      />
    );
  }

  if (layer.type === 'text') {
    return (
      <KonvaText
        ref={textRef}
        x={layer.x}
        y={layer.y}
        width={layer.maxWidth}
        text={layer.text}
        fontFamily={layer.font}
        fontSize={layer.size}
        fill={layer.color}
        shadowColor="#000"
        shadowBlur={6}
        shadowOpacity={0.35}
        shadowOffset={{ x: 0, y: 2 }}
        wrap="word"
        ellipsis
        listening={false}
        onTransformEnd={() => textRef.current?.cache()}
      />
    );
  }

  if (layer.type === 'shape') {
    return (
      <Group x={layer.x} y={layer.y} listening={false} ref={shapeRef}>
        <Rect width={layer.w} height={layer.h} cornerRadius={18} fill={layer.fill} />
        {layer.text ? (
          <KonvaText
            text={layer.text}
            fill={layer.textColor ?? '#fff'}
            fontFamily="Inter-Bold"
            fontSize={28}
            align="center"
            verticalAlign="middle"
            width={layer.w}
            height={layer.h}
            shadowColor="rgba(0,0,0,0.15)"
            shadowBlur={12}
            shadowOffset={{ x: 0, y: 4 }}
          />
        ) : null}
      </Group>
    );
  }

  return null;
};

export function CanvasStage({ layout }: { layout: LayoutSpec }) {
  const zoom = useArcStore((s) => s.zoom);
  const assets = useArcStore((s) => ({ packshot: s.packshot, logo: s.logo, brandLogo: s.logo, background: s.background }));
  const showSafe = useArcStore((s: any) => s.showSafeMargins ?? true);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [containerWidth, setContainerWidth] = useState<number>(layout.canvas.width);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const observer = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry?.contentRect?.width) setContainerWidth(entry.contentRect.width);
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const scale = useMemo(() => {
    if (!containerWidth) return zoom;
    return Math.min(zoom, containerWidth / layout.canvas.width);
  }, [containerWidth, layout.canvas.width, zoom]);

  const safeRect = useMemo(
    () => ({
      x: layout.guidance.safeMargins,
      y: layout.guidance.safeMargins,
      width: layout.canvas.width - layout.guidance.safeMargins * 2,
      height: layout.canvas.height - layout.guidance.safeMargins * 2
    }),
    [layout]
  );

  const bg = layout.canvas.background;

  return (
    <div ref={containerRef} className="glass-panel rounded-2xl border border-white/5 p-3 shadow-panel overflow-hidden">
      <Stage
        width={layout.canvas.width * scale}
        height={layout.canvas.height * scale}
        scaleX={scale}
        scaleY={scale}
        className="bg-black/40 rounded-xl overflow-hidden"
      >
        <Layer>
          {bg?.type === 'gradient' && bg.gradient ? (
            bg.gradient.type === 'radial' ? (
              <>
                <Rect width={layout.canvas.width} height={layout.canvas.height} fill={bg?.value ?? '#111827'} />
                {[0.35, 0.65, 1.0].map((scale, i) => (
                  <Circle
                    key={`rad-${i}`}
                    x={layout.canvas.width / 2}
                    y={layout.canvas.height / 2}
                    radius={(layout.canvas.width / 2) * scale}
                    fillLinearGradientStartPoint={{ x: 0, y: 0 }}
                    fillLinearGradientEndPoint={{ x: layout.canvas.width, y: layout.canvas.height }}
                    fillLinearGradientColorStops={[0, bg.gradient?.from ?? '#6E56CF', 1, bg.gradient?.to ?? '#C74BEB']}
                    opacity={0.4 - i * 0.1}
                  />
                ))}
              </>
            ) : (
              <Rect
                width={layout.canvas.width}
                height={layout.canvas.height}
                fillLinearGradientStartPoint={{ x: 0, y: 0 }}
                fillLinearGradientEndPoint={{ x: layout.canvas.width, y: layout.canvas.height }}
                fillLinearGradientColorStops={[0, bg.gradient?.from ?? '#6E56CF', 1, bg.gradient?.to ?? '#C74BEB']}
              />
            )
          ) : (
            <Rect width={layout.canvas.width} height={layout.canvas.height} fill={bg?.value ?? '#111827'} />
          )}
          {layout.layers.map((layer) => (
            <LayerRenderer key={layer.id} layer={layer} assets={assets} />
          ))}
          {showSafe ? (
            <Rect
              x={safeRect.x}
              y={safeRect.y}
              width={safeRect.width}
              height={safeRect.height}
              stroke="rgba(255,255,255,0.08)"
              dash={[8, 6]}
              listening={false}
            />
          ) : null}
        </Layer>
      </Stage>
    </div>
  );
}
