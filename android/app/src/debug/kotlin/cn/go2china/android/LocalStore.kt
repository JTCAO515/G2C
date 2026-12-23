package cn.go2china.android

import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.nio.file.StandardCopyOption.ATOMIC_MOVE
import java.security.MessageDigest
import java.util.UUID

data class Session(val account: Account, val language: Language, val demo: DemoView? = null, val missingReceipt: Boolean = false)

// One process, serialized commands. The selector contains no history. A switch only
// publishes the destination after its own file has been read and validated.
class LocalStore(private val directory: File, private val initialLanguage: Language) {
    private val demo by lazy { JourneyDemo(directory) }

    fun exercise(step: DemoStep): Session {
        val session = open()
        if (session.account.owner != Owner.A) return session
        return session.copy(demo = demo.run(step))
    }

    private val selector = File(directory, "active")
    private fun file(owner: Owner) = File(directory, "sandbox-$owner")

    fun open(): Session {
        if (Files.notExists(selector.toPath())) {
            if (Owner.entries.any { file(it).exists() }) throw IOException("Missing active account")
            Owner.entries.forEach { writeAccount(Account(it)) }
            select(Owner.A, initialLanguage)
        }
        val (owner, language) = selector.decode { Owner.valueOf(readUTF()) to Language.valueOf(readUTF()) }
        return Session(readAccount(owner), language)
    }

    fun switchTo(owner: Owner, language: Language): Session {
        readAccount(owner)
        demo.leave()
        select(owner, language)
        return open()
    }

    private fun select(owner: Owner, language: Language) = selector.encode {
        writeUTF(owner.name)
        writeUTF(language.name)
    }

    fun update(owner: Owner, edit: (Account) -> Account): Session {
        val active = open()
        if (owner != active.account.owner) return active
        val next = edit(active.account)
        if (next == active.account) return active
        if (next.owner != owner) throw IOException("Account mismatch")
        writeAccount(next)
        return open()
    }

    private fun writeAccount(next: Account) = file(next.owner).encode {
        writeUTF(next.owner.name)
        writeInt(next.turns.size)
        for (turn in next.turns) {
            writeUTF(turn.question)
            writeUTF(turn.answer)
        }
        next.journey?.let { j ->
            write(Beijing.fingerprint)
            writeTrip(j.trip)
            writeLong(j.savedAt ?: 0)
            writeUTF(j.proposal?.ref.orEmpty())
            j.proposal?.let { writeTrip(it.base); writeLong(it.expires) }
            writeUTF(j.unknown.orEmpty())
            writeUTF(j.receipt?.actionId.orEmpty())
            j.receipt?.let { writeTrip(it.committed) }
        }
        // Trailing extension keeps pre-message sandbox files readable.
        writeUTF("lio.4")
        next.turns.forEach { writeUTF(it.mid.orEmpty()) }
        writeBoolean(next.message != null)
        next.message?.let { pending ->
            writeUTF(pending.id)
            writeUTF(pending.body)
            writeUTF(pending.digest)
            writeUTF(pending.answer.orEmpty())
            writeUTF(pending.proposal?.ref.orEmpty())
            pending.proposal?.let { writeLong(it.expires) }
        }
    }

    private fun readAccount(owner: Owner) = file(owner).decode {
        require(readUTF() == owner.name)
        val turns = MutableList(readInt().also { require(it in 0..HISTORY_LIMIT) }) {
            Turn(readUTF(), readUTF()).also { require(it.question.length <= MAX_QUESTION && it.answer.isNotBlank()) }
        }
        val journey = if (owner == Owner.B) null else {
            require(ByteArray(32).also { readFully(it) }.contentEquals(Beijing.fingerprint))
            val trip = readTrip()
            val savedAt = readLong().also { require(it >= 0) }.takeIf { it > 0 }
            val proposal = readUTF().takeIf { it.isNotEmpty() }?.let {
                require(UUID.fromString(it).toString() == it)
                Proposal(it, readTrip(), readLong()).also { p -> require(p.base == trip && p.expires > 0) }
            }
            val unknown = readUTF().takeIf { it.isNotEmpty() }
            if (unknown != null) require(proposal == null && "app-" + UUID.fromString(unknown.removePrefix("app-")) == unknown)
            val receipt = readUTF().takeIf { it.isNotEmpty() }?.let {
                require(it == unknown)
                val changed = readTrip()
                require(changed == trip.copy(version = trip.version + 1, indoors = !trip.indoors))
                Receipt(it, changed)
            }
            Journey(trip, proposal, unknown, receipt, savedAt)
        }
        if (available() == 0) return@decode Account(owner, journey, turns)
        require(readUTF() == "lio.4")
        val ids = mutableSetOf<String>()
        for (i in turns.indices) {
            val mid = readUTF()
            if (mid.isEmpty()) continue
            require(UUID.fromString(mid).toString() == mid && ids.add(mid))
            turns[i] = turns[i].copy(mid = mid)
        }
        val message = if (readBoolean()) {
            val id = readUTF()
            require(UUID.fromString(id).toString() == id && id !in ids)
            val body = readUTF()
            val digest = readUTF()
            val answer = readUTF().takeIf { it.isNotEmpty() }
            val proposal = readUTF().takeIf { it.isNotEmpty() }?.let {
                require(UUID.fromString(it).toString() == it && journey != null &&
                    journey.proposal == null && journey.unknown == null && answer != null)
                Proposal(it, journey.trip, readLong().also { expires -> require(expires > 0) })
            }
            PendingMessage(id, body, digest, answer, proposal).also { it.original() }
        } else null
        Account(owner, journey, turns, message)
    }

    private fun DataOutputStream.writeTrip(trip: Trip) {
        writeInt(trip.version)
        writeBoolean(trip.indoors)
        writeBoolean(trip.renamed)
    }

    private fun DataInputStream.readTrip() =
        Trip(readInt().also { require(it in 1 until Int.MAX_VALUE) }, readBoolean(), readBoolean())

}

internal fun File.encode(block: DataOutputStream.() -> Unit) {
    val bytes = ByteArrayOutputStream()
    DataOutputStream(bytes).use { it.block() }
    val body = bytes.toByteArray()
    val temp = File(parentFile, "$name.tmp")
    temp.outputStream().use {
        it.write(MessageDigest.getInstance("SHA-256").digest(body))
        it.write(body)
        it.fd.sync()
    }
    Files.move(temp.toPath(), toPath(), ATOMIC_MOVE)
}

internal fun <T> File.decode(block: DataInputStream.() -> T): T {
    try {
        require(length() in 33..512_000)
        val bytes = readBytes()
        val digest = MessageDigest.getInstance("SHA-256")
        digest.update(bytes, 32, bytes.size - 32)
        require(digest.digest().contentEquals(bytes.copyOf(32)))
        return DataInputStream(ByteArrayInputStream(bytes, 32, bytes.size - 32)).use {
            val value = it.block()
            require(it.read() == -1)
            value
        }
    } catch (e: IllegalArgumentException) {
        throw IOException("Invalid sandbox record", e)
    }
}
