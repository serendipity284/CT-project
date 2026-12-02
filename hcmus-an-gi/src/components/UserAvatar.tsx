import { useEffect, useState } from "react";

type Props = { name: string; url?: string | null; size?: number };

/** Avatar tròn: có ảnh thì hiện ảnh, không thì hiện chữ cái đầu của tên. */
export function UserAvatar({ name, url, size = 40 }: Props) {
    const [bad, setBad] = useState(false);
    useEffect(() => setBad(false), [url]);
    const style = { width: size, height: size, fontSize: size * 0.45 };

    if (url && !bad) {
        return (
            <img className="hx-avatar-circle" style={style} src={url} alt={name}
                onError={() => setBad(true)} />
        );
    }
    return (
        <span className="hx-avatar-circle hx-avatar-fallback" style={style} aria-hidden="true">
            {(name.trim()[0] ?? "?").toUpperCase()}
        </span>
    );
}