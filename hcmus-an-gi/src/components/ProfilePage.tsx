import { useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { UserAvatar } from "./UserAvatar";
import { avatarSrc, resetAvatarApi, uploadAvatar } from "../lib/api";
import { shrinkImage } from "../lib/image";

type Props = {
    name: string;
    email: string;
    avatarUrl: string | null;
    canEdit: boolean; // chỉ sửa được ảnh khi có backend
    onBack: () => void;
    onAvatarChange: (url: string | null) => void;
};

export function ProfilePage({ name, email, avatarUrl, canEdit, onBack, onAvatarChange }: Props) {
    const fileRef = useRef<HTMLInputElement>(null);
    const [busy, setBusy] = useState(false);
    const [msg, setMsg] = useState("");

    async function pick(file?: File) {
        if (!file) return;
        setBusy(true);
        setMsg("");
        try {
            const res = await uploadAvatar(await shrinkImage(file, 800));
            onAvatarChange(avatarSrc(res.user.avatar_url));
            setMsg("Đã cập nhật ảnh đại diện.");
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi tải ảnh");
        } finally {
            setBusy(false);
        }
    }

    async function reset() {
        setBusy(true);
        setMsg("");
        try {
            await resetAvatarApi();
            onAvatarChange(null);
        } catch (e) {
            setMsg(e instanceof Error ? e.message : "Lỗi");
        } finally {
            setBusy(false);
        }
    }

    return (
        <div className="hx-app">
            <header className="hx-header">
                <h1 className="hx-logo">HCMUS ĂN GÌ</h1>
            </header>
            <div className="hx-page">
                <div className="hx-page-bar">
                    <button type="button" className="hx-back-btn" onClick={onBack}>
                        <ArrowLeft size={18} /> Quay lại
                    </button>
                    <h2 className="hx-page-title">Trang cá nhân</h2>
                    <span style={{ width: "7rem" }} />
                </div>

                <div className="hx-page-body hx-profile">
                    <UserAvatar name={name} url={avatarUrl} size={112} />
                    <h3 className="hx-page-h3">{name}</h3>
                    <p className="hx-muted">{email}</p>

                    {canEdit ? (
                        <div className="hx-profile-actions">
                            <input ref={fileRef} type="file" accept="image/*" hidden
                                onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
                            <button type="button" className="hx-switch" disabled={busy}
                                onClick={() => fileRef.current?.click()}>
                                {busy ? "Đang xử lý…" : "Đổi ảnh đại diện"}
                            </button>
                            {avatarUrl && (
                                <button type="button" className="hx-back-btn" disabled={busy} onClick={() => void reset()}>
                                    Dùng ảnh mặc định
                                </button>
                            )}
                        </div>
                    ) : (
                        <p className="hx-muted">Cần bật backend (VITE_API_URL) để đổi ảnh đại diện.</p>
                    )}
                    {msg && <p className="hx-muted">{msg}</p>}
                </div>
            </div>
        </div>
    );
}