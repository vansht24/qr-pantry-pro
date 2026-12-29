import { useEffect, useRef, useState } from "react";
import { Camera } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

function cameraError(error: unknown) {
  switch ((error as Error)?.name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Camera permission denied. Allow camera access in browser and system settings.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No camera available. Check your device.";
    case "NotReadableError":
    case "AbortError":
      return "Camera busy or unavailable. Close other camera apps and retry.";
    default:
      return "Camera could not start. Retry or enter the code manually.";
  }
}

export function CameraScanner({
  onCode,
  label,
}: {
  onCode: (code: string) => void;
  label?: string;
}) {
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  const [manual, setManual] = useState("");
  const [preview, setPreview] = useState<HTMLVideoElement | null>(null);
  const accepted = useRef(false);

  function accept(code: string) {
    if (accepted.current || !code.trim()) return;
    accepted.current = true;
    setOpen(false);
    onCode(code.trim());
  }

  // Keep the current cart handler without reopening the camera on every render.
  const callback = useRef(accept);
  useEffect(() => {
    callback.current = accept;
  });

  useEffect(() => {
    if (!open || !preview) return;
    let cancelled = false;
    let stream: MediaStream | undefined;
    let timer: number | undefined;
    let resetReader: (() => void) | undefined;

    function stop() {
      if (cancelled) return;
      cancelled = true;
      window.clearInterval(timer);
      resetReader?.();
      stream?.getTracks().forEach((track) => {
        track.onended = null;
        track.stop();
      });
      if (preview) preview.srcObject = null;
    }

    async function start(element: HTMLVideoElement) {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError(
          "Camera unavailable. Use localhost or HTTPS and a supported browser.",
        );
        return;
      }
      try {
        // Prefer rear cameras on phones without requiring one on laptops.
        const media = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: "environment" },
            width: { ideal: 1280 },
          },
          audio: false,
        });
        if (cancelled) {
          media.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = media;
        media.getVideoTracks().forEach(
          (track) =>
            (track.onended = () => {
              if (cancelled) return;
              stop();
              setError("Camera disconnected. Check your device and retry.");
            }),
        );
        element.srcObject = media;
        await element.play();
        if (cancelled) return;
        const {
          BrowserMultiFormatReader,
          NotFoundException,
          FormatException,
          ChecksumException,
        } = await import("@zxing/library");
        if (cancelled) return;
        const reader = new BrowserMultiFormatReader();
        resetReader = () => reader.reset();
        timer = window.setInterval(() => {
          if (cancelled || element.readyState < 2 || !element.videoWidth)
            return;
          let code: string;
          try {
            code = reader.decode(element).getText().trim();
          } catch (e) {
            if (
              e instanceof NotFoundException ||
              e instanceof FormatException ||
              e instanceof ChecksumException
            )
              return;
            stop();
            setError(
              "Could not read camera frames. Retry or enter the code manually.",
            );
            return;
          }
          if (code) {
            stop();
            callback.current(code);
          }
        }, 250);
      } catch (e) {
        if (cancelled) return;
        stop();
        setError(cameraError(e));
      }
    }

    void start(preview);
    return stop;
  }, [open, attempt, preview]);

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        accepted.current = !next;
        setManual("");
        setError("");
        setOpen(next);
      }}
    >
      <DialogTrigger asChild>
        <Button type="button" variant="outline" aria-label="Scan with camera">
          <Camera className="h-4 w-4" />
          {label}
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md max-h-[90vh] overflow-auto">
        <DialogHeader>
          <DialogTitle>Scan a product</DialogTitle>
          <DialogDescription>
            Hold one QR code or barcode in view.
          </DialogDescription>
        </DialogHeader>
        <video
          ref={setPreview}
          muted
          playsInline
          autoPlay
          hidden={!!error}
          className="h-56 w-full rounded-lg bg-black object-contain"
        />
        {error && (
          <>
            <p role="alert">{error}</p>
            <Button
              type="button"
              onClick={() => {
                setError("");
                setAttempt((n) => n + 1);
              }}
            >
              Retry camera
            </Button>
          </>
        )}
        <div className="flex gap-2">
          <Input
            aria-label="Manual product code"
            placeholder="Enter QR or barcode"
            value={manual}
            onChange={(e) => setManual(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                accept(manual);
              }
            }}
          />
          <Button
            type="button"
            disabled={!manual.trim()}
            onClick={() => accept(manual)}
          >
            Use code
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
