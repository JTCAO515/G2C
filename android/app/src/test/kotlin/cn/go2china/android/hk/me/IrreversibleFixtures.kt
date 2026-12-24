package cn.go2china.android.hk.me

import cn.go2china.android.hk.core.HkClient
import java.time.Instant

// A test-only simulation of a native consent journal. No request encoding or receipt decoding here.
internal class TestDecisions(override val device: DeviceHost) : DecisionJournal {
    private var decision: Approval? = null
    private var spent: ByteArray? = null
    var corruptReadback = false
    var afterSave: () -> Unit = {}

    fun decide(review: Review,ack: Acknowledgement,expires: Instant = Instant.now().plusSeconds(60)): TestDecisions {
        check(spent == null)
        decision = Approval(review,ack,expires,device)
        return this
    }
    override fun approved() = decision
    override fun dispatched(review: Review): ByteArray? =
        spent?.let { if (corruptReadback) byteArrayOf() else it.copyOf() }
    override fun consumeAndStore(decision: Approval,original: ByteArray) {
        check(this.decision === decision && spent == null)
        spent = original.copyOf()
        this.decision = null
        afterSave()
    }
}

internal class TestHost(override val client: HkClient) : CleanupHost {
    override val device = "device"
    override val stateRef = "a".repeat(64)
    override val scopeDigest = "b".repeat(64)
    private val stored = mutableMapOf<Record,ByteArray>()
    private val secure = mutableListOf<Any>()
    override fun original(kind: Record) = stored[kind]?.copyOf()
    override fun storeNew(kind: Record,raw: ByteArray) { check(stored.putIfAbsent(kind,raw) == null) }
    lateinit var latestBinding: Binding
    override fun keep(binding: Binding) { latestBinding = binding; secure.add(binding) }
    override fun keep(invocation: Invocation) { secure.add(invocation) }
    override fun keep(prepared: Prepared) { secure.add(prepared) }
    override fun lastVerifiedOfflineSync(): Instant = error("No offline sync")
    override fun nativeEvidence(invocation: Invocation): NativeEvidence = error("No native result")
}

internal fun Erasure.submit(confirmedDerivedRange: Boolean): ErasureProgress {
    val fixture = api.client
    require(fixture is Fixture && confirmedDerivedRange && expected < Long.MAX_VALUE)
    return submit(TestDecisions(fixture.device).decide(requireNotNull(review),Acknowledgement.ERASE_ITEM_AND_TRIP_DERIVATIVES))
}

internal fun Prepared.confirm(confirmation: String): AccountStatus {
    val fixture = api.client
    require(fixture is Fixture && phase == "prepared" && confirmation == "DELETE_ACCOUNT")
    return confirm(TestDecisions(fixture.device).decide(review,Acknowledgement.DELETE_ACCOUNT))
}

internal class TestMemorySubmission(private val action: MemoryAction,device: DeviceHost) {
    private val journal = action.review?.let {
        TestDecisions(device).decide(it,Acknowledgement.STOP_ITEM_AND_SOURCES)
    }
    fun submit() = action.submit(journal)
    fun original() = action.original()
}
