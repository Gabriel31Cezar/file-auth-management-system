import hashlib
import mimetypes
import secrets
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models import FileRecord, ShareLink, TagRule, User
from organizer import organize_file
from schemas import (
    FileOut,
    FileRename,
    FileTagsUpdate,
    ShareLinkCreate,
    ShareLinkOut,
    TagRuleCreate,
    TagRuleOut,
)

router = APIRouter(prefix="/files", tags=["Arquivos"])

STORAGE_DIR = Path(__file__).parent / "storage"
INBOX_DIR = STORAGE_DIR / "inbox"
ORGANIZED_DIR = STORAGE_DIR / "organized"
MAX_SIZE = 50 * 1024 * 1024  # 50 MB


def _normalizar_tags(texto: str) -> str:
    vistas: set[str] = set()
    resultado: list[str] = []
    for parte in texto.split(","):
        limpa = parte.strip()
        chave = limpa.lower()
        if limpa and chave not in vistas:
            vistas.add(chave)
            resultado.append(limpa)
    return ", ".join(resultado)


def _obter_registro_e_caminho(file_id: int, user: User, db: Session) -> tuple[FileRecord, Path]:
    registro: FileRecord | None = db.execute(
        select(FileRecord).where(
            FileRecord.id == file_id,
            FileRecord.owner_id == user.id,
        )
    ).scalar_one_or_none()
    if registro is None:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")

    base_usuario = (ORGANIZED_DIR / user.username).resolve()
    caminho = (base_usuario / registro.stored_path).resolve()
    if not caminho.is_relative_to(base_usuario) or not caminho.exists():
        raise HTTPException(status_code=404, detail="Arquivo físico não encontrado.")
    return registro, caminho


def _aplicar_regras_de_tag(nome_arquivo: str, user_id: int, db: Session) -> str:
    regras = list(db.scalars(select(TagRule).where(TagRule.owner_id == user_id)))
    nome_lower = nome_arquivo.lower()
    aplicadas = [r.tag for r in regras if r.keyword.lower() in nome_lower]
    return _normalizar_tags(", ".join(aplicadas))


@router.post("/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED)
def upload_file(
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    nome = Path((arquivo.filename or "").replace("\\", "/")).name
    if nome in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="Arquivo sem nome válido.")

    pasta_temp = INBOX_DIR / uuid.uuid4().hex
    pasta_temp.mkdir(parents=True)
    temporario = pasta_temp / nome
    tamanho = 0
    hasher = hashlib.sha256()

    try:
        with temporario.open("wb") as saida:
            while bloco := arquivo.file.read(1024 * 1024):
                tamanho += len(bloco)
                if tamanho > MAX_SIZE:
                    raise HTTPException(
                        status_code=413, detail="Arquivo maior que 50 MB."
                    )
                hasher.update(bloco)
                saida.write(bloco)

        file_hash = hasher.hexdigest()
        duplicado = (
            db.scalar(
                select(FileRecord.id).where(
                    FileRecord.owner_id == user.id,
                    FileRecord.file_hash == file_hash,
                )
            )
            is not None
        )
        resultado = organize_file(temporario, ORGANIZED_DIR / user.username)
    finally:
        shutil.rmtree(pasta_temp, ignore_errors=True)

    registro = FileRecord()
    registro.owner_id = user.id
    registro.original_name = nome
    registro.category = resultado["categoria"]
    registro.stored_path = resultado["destino"]
    registro.size = tamanho
    registro.file_hash = file_hash
    registro.tags = _aplicar_regras_de_tag(nome, user.id, db)
    registro.status = "Duplicado" if duplicado else "Organizado"

    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


@router.get("", response_model=list[FileOut])
def listar_historico(
    busca: str | None = None,
    categoria: str | None = None,
    tag: str | None = None,
    limite: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    consulta = select(FileRecord).where(FileRecord.owner_id == user.id)
    if busca:
        consulta = consulta.where(FileRecord.original_name.ilike(f"%{busca}%"))
    if categoria:
        consulta = consulta.where(FileRecord.category == categoria)
    if tag:
        consulta = consulta.where(FileRecord.tags.ilike(f"%{tag}%"))
    consulta = consulta.order_by(FileRecord.created_at.desc()).limit(limite)
    return list(db.scalars(consulta))


# ---------- Regras automáticas de etiquetas ----------
@router.get("/rules", response_model=list[TagRuleOut])
def listar_regras(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    consulta = (
        select(TagRule)
        .where(TagRule.owner_id == user.id)
        .order_by(TagRule.created_at.desc())
    )
    return list(db.scalars(consulta))


@router.post("/rules", response_model=TagRuleOut, status_code=status.HTTP_201_CREATED)
def criar_regra(
    dados: TagRuleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    palavra = dados.keyword.strip()
    etiqueta = dados.tag.strip()
    if not palavra or not etiqueta:
        raise HTTPException(status_code=400, detail="Informe palavra-chave e etiqueta.")

    regra = TagRule()
    regra.owner_id = user.id
    regra.keyword = palavra
    regra.tag = etiqueta

    db.add(regra)
    db.commit()
    db.refresh(regra)
    return regra


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_regra(
    rule_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    regra: TagRule | None = db.execute(
        select(TagRule).where(
            TagRule.id == rule_id,
            TagRule.owner_id == user.id,
        )
    ).scalar_one_or_none()
    if regra is None:
        raise HTTPException(status_code=404, detail="Regra não encontrada.")
    db.delete(regra)
    db.commit()


# ---------- Acesso público via link temporário ----------
@router.get("/shared/{token}")
def acessar_link_temporario(
    token: str,
    db: Session = Depends(get_db),
):
    link: ShareLink | None = db.execute(
        select(ShareLink).where(ShareLink.token == token)
    ).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="Link inválido ou não encontrado.")

    agora_utc = datetime.now(timezone.utc)
    expira = link.expires_at
    if expira.tzinfo is None:
        expira = expira.replace(tzinfo=timezone.utc)
    if agora_utc > expira:
        raise HTTPException(status_code=410, detail="Este link expirou.")

    if link.max_downloads is not None and link.download_count >= link.max_downloads:
        raise HTTPException(status_code=410, detail="Limite de downloads atingido.")

    dono: User | None = db.execute(
        select(User).where(User.id == link.owner_id)
    ).scalar_one_or_none()
    registro: FileRecord | None = db.execute(
        select(FileRecord).where(FileRecord.id == link.file_id)
    ).scalar_one_or_none()
    if dono is None or registro is None:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")

    base_usuario = (ORGANIZED_DIR / dono.username).resolve()
    caminho = (base_usuario / registro.stored_path).resolve()
    if not caminho.is_relative_to(base_usuario) or not caminho.exists():
        raise HTTPException(status_code=404, detail="Arquivo físico não encontrado.")

    link.download_count += 1
    db.commit()
    return FileResponse(path=caminho, filename=registro.original_name)


# ---------- Ações individuais nos arquivos ----------
@router.get("/{file_id}/download")
def baixar_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    return FileResponse(path=caminho, filename=registro.original_name)


@router.get("/{file_id}/preview")
def visualizar_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    tipo, _ = mimetypes.guess_type(registro.original_name)
    return FileResponse(
        path=caminho,
        media_type=tipo or "application/octet-stream",
        headers={"Content-Disposition": "inline"},
    )


@router.post("/{file_id}/share", response_model=ShareLinkOut, status_code=status.HTTP_201_CREATED)
def criar_link_temporario(
    file_id: int,
    dados: ShareLinkCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, _ = _obter_registro_e_caminho(file_id, user, db)
    token = secrets.token_urlsafe(24)
    expira = datetime.now(timezone.utc) + timedelta(hours=dados.expires_in_hours)

    link = ShareLink()
    link.file_id = registro.id
    link.owner_id = user.id
    link.token = token
    link.expires_at = expira
    link.max_downloads = dados.max_downloads
    link.download_count = 0

    db.add(link)
    db.commit()
    db.refresh(link)

    base_url = str(request.base_url).rstrip("/")
    return {
        "id": link.id,
        "token": token,
        "url": f"{base_url}/files/shared/{token}",
        "expires_at": expira,
        "max_downloads": dados.max_downloads,
        "download_count": 0,
    }


@router.patch("/{file_id}/tags", response_model=FileOut)
def atualizar_tags(
    file_id: int,
    dados: FileTagsUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, _ = _obter_registro_e_caminho(file_id, user, db)
    registro.tags = _normalizar_tags(dados.tags)
    db.commit()
    db.refresh(registro)
    return registro


@router.patch("/{file_id}", response_model=FileOut)
def renomear_arquivo(
    file_id: int,
    dados: FileRename,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, _ = _obter_registro_e_caminho(file_id, user, db)
    novo_nome = Path(dados.original_name.replace("\\", "/")).name.strip()
    if novo_nome in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido.")
    registro.original_name = novo_nome
    db.commit()
    db.refresh(registro)
    return registro


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    db.execute(delete(ShareLink).where(ShareLink.file_id == registro.id))
    caminho.unlink(missing_ok=True)
    db.delete(registro)
    db.commit()