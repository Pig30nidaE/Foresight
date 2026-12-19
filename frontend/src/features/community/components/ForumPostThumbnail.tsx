"use client";

import PositionThumbnail from "@/shared/components/ui/PositionThumbnail";

type Props = {
  thumbnailFen?: string | null;
  thumbnailImageUrl?: string | null;
};

export default function ForumPostThumbnail({ thumbnailFen, thumbnailImageUrl }: Props) {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden">
      {thumbnailImageUrl ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={thumbnailImageUrl} referrerPolicy="no-referrer" alt="" loading="lazy" className="size-full object-cover" />
      ) : thumbnailFen && <PositionThumbnail fen={thumbnailFen} />}
    </div>
  );
}
