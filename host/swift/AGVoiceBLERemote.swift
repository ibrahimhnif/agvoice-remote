// =============================================================================
// AGVoiceBLERemote.swift — Drop-In Zero-Dependency CoreBluetooth Client
// Target: https://github.com/ibrahimhnif/AGVoice (macOS 14+, pure Swift)
// =============================================================================
// Wire protocol: docs/PROTOCOL.md
//   - Service : A6701CE0-0001-4B5E-9A1F-000000000001
//   - Mic TX  : A6701CE0-0002-4B5E-9A1F-000000000001 (Notify, 16 kHz IMA-ADPCM)
//   - Spk RX  : A6701CE0-0003-4B5E-9A1F-000000000001 (WriteNR, 16 kHz IMA-ADPCM)
//   - Events  : A6701CE0-0004-4B5E-9A1F-000000000001 (Notify, 4-byte ControlEvent)
//   - HostCmd : A6701CE0-0005-4B5E-9A1F-000000000001 (Write / WriteNR)
//   - Battery : 0x180F / 0x2A19 (Standard BLE Battery Service)
// =============================================================================

import CoreBluetooth
import Foundation

public final class AGVoiceBLERemote: NSObject, ObservableObject {
    public enum Button: UInt8, Sendable {
        case none   = 0
        case ptt    = 1
        case pin    = 2
        case cancel = 3
    }

    public enum EventType: UInt8, Sendable {
        case buttonDown       = 0x01
        case buttonUpTap      = 0x02 // Released < 300 ms
        case buttonUpHold     = 0x03 // Released >= 300 ms
        case buttonHoldTick   = 0x04 // Fired at 300 ms while held
        case micStreamStarted = 0x10
        case micStreamStopped = 0x11
    }

    public enum LEDState: UInt8, Sendable {
        case off          = 0
        case connected    = 1
        case listening    = 2
        case transcribing = 3
        case liveChat     = 4
        case speaking     = 5
        case error        = 6
    }

    public enum Chime: UInt8, Sendable {
        case start     = 1
        case stop      = 2
        case sent      = 3
        case cancel    = 4
        case error     = 5
        case connected = 6
    }

    public struct ControlEvent: Sendable {
        public let type: EventType
        public let button: Button
        public let durationMs: UInt16
    }

    // GATT UUIDs
    private static let serviceUUID  = CBUUID(string: "A6701CE0-0001-4B5E-9A1F-000000000001")
    private static let micTxUUID    = CBUUID(string: "A6701CE0-0002-4B5E-9A1F-000000000001")
    private static let spkRxUUID    = CBUUID(string: "A6701CE0-0003-4B5E-9A1F-000000000001")
    private static let eventsUUID   = CBUUID(string: "A6701CE0-0004-4B5E-9A1F-000000000001")
    private static let hostCmdUUID  = CBUUID(string: "A6701CE0-0005-4B5E-9A1F-000000000001")
    private static let battSvcUUID  = CBUUID(string: "180F")
    private static let battLvlUUID  = CBUUID(string: "2A19")

    // Published UI state for AGVoice Menu Bar / HUD
    @Published public private(set) var isConnected: Bool = false
    @Published public private(set) var isStreamingMic: Bool = false
    @Published public private(set) var batteryPercent: Int? = nil
    @Published public private(set) var deviceName: String? = nil

    // Callbacks — wire directly into AGVoice's HotkeyManager & GeminiLiveClient (16 kHz PCM!)
    public var onControlEvent: ((ControlEvent) -> Void)?
    public var onMicAudioPCM16kHz: (([Int16]) -> Void)?
    public var onMicAudioData16kHzLE: ((Data) -> Void)?

    private let bleQueue = DispatchQueue(label: "com.agvoice.ble.remote", qos: .userInteractive)
    private var central: CBCentralManager!
    private var peripheral: CBPeripheral?
    private var spkRxChar: CBCharacteristic?
    private var hostCmdChar: CBCharacteristic?

    private var txSeq: UInt16 = 0
    private var shouldScan = false

    public override init() {
        super.init()
        self.central = CBCentralManager(delegate: self, queue: bleQueue)
    }

    public func start() {
        bleQueue.async {
            self.shouldScan = true
            if self.central.state == .poweredOn && self.peripheral == nil {
                self.beginScan()
            }
        }
    }

    public func stop() {
        bleQueue.async {
            self.shouldScan = false
            self.central.stopScan()
            if let p = self.peripheral {
                self.central.cancelPeripheralConnection(p)
            }
        }
    }

    // MARK: - Host -> Remote Commands

    public func setLED(_ state: LEDState) {
        sendCommand(0x01, arg: state.rawValue)
    }

    public func setMicStreaming(_ enabled: Bool) {
        sendCommand(0x02, arg: enabled ? 1 : 0)
    }

    public func playChime(_ chime: Chime) {
        sendCommand(0x03, arg: chime.rawValue)
    }

    public func setVolume(_ percent: UInt8) {
        sendCommand(0x04, arg: min(percent, 100))
    }

    public func flushSpeaker() {
        sendCommand(0x05, arg: 0)
    }

    /// Streams 16 kHz signed 16-bit mono PCM (e.g. TTS audio) to the remote's GY-PCM5102 DAC.
    public func streamSpeakerPCM16kHz(_ samples: [Int16]) {
        bleQueue.async { [weak self] in
            guard let self, let p = self.peripheral, let ch = self.spkRxChar else { return }
            let frameSize = 320 // 20 ms @ 16 kHz
            var padded = samples
            let rem = padded.count % frameSize
            if rem != 0 {
                padded.append(contentsOf: repeatElement(Int16(0), count: frameSize - rem))
            }

            var enc = IMAADPCMState()
            var offset = 0
            while offset < padded.count {
                let slice = Array(padded[offset..<(offset + frameSize)])
                var pkt = Data(capacity: 6 + frameSize / 2)
                var seqLE = self.txSeq.littleEndian
                var predLE = Int16(clamping: enc.predictor).littleEndian
                pkt.append(Data(bytes: &seqLE, count: 2))
                pkt.append(Data(bytes: &predLE, count: 2))
                pkt.append(UInt8(enc.stepIndex))
                pkt.append(offset == 0 ? 0x01 : 0x00)
                pkt.append(enc.encodeBlock(slice))

                self.txSeq &+= 1
                p.writeValue(pkt, for: ch, type: .withoutResponse)
                offset += frameSize
                Thread.sleep(forTimeInterval: 0.0195)
            }
        }
    }

    private func sendCommand(_ cmd: UInt8, arg: UInt8) {
        bleQueue.async { [weak self] in
            guard let self, let p = self.peripheral, let ch = self.hostCmdChar else { return }
            p.writeValue(Data([cmd, arg]), for: ch, type: .withoutResponse)
        }
    }

    private func beginScan() {
        central.scanForPeripherals(
            withServices: [Self.serviceUUID],
            options: [CBCentralManagerScanOptionAllowDuplicatesKey: false]
        )
    }
}

// MARK: - CBCentralManagerDelegate & CBPeripheralDelegate

extension AGVoiceBLERemote: CBCentralManagerDelegate, CBPeripheralDelegate {
    public func centralManagerDidUpdateState(_ central: CBCentralManager) {
        if central.state == .poweredOn && shouldScan && peripheral == nil {
            beginScan()
        }
    }

    public func centralManager(
        _ central: CBCentralManager,
        didDiscover peripheral: CBPeripheral,
        advertisementData: [String: Any],
        rssi RSSI: NSNumber
    ) {
        self.peripheral = peripheral
        peripheral.delegate = self
        central.stopScan()
        central.connect(peripheral, options: nil)
    }

    public func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        DispatchQueue.main.async {
            self.isConnected = true
            self.deviceName = peripheral.name ?? "AGVoice-Remote"
        }
        peripheral.discoverServices([Self.serviceUUID, Self.battSvcUUID])
    }

    public func centralManager(
        _ central: CBCentralManager,
        didDisconnectPeripheral peripheral: CBPeripheral,
        error: Error?
    ) {
        self.peripheral = nil
        self.spkRxChar = nil
        self.hostCmdChar = nil
        DispatchQueue.main.async {
            self.isConnected = false
            self.isStreamingMic = false
        }
        if shouldScan && central.state == .poweredOn {
            beginScan()
        }
    }

    public func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard let services = peripheral.services else { return }
        for svc in services {
            if svc.uuid == Self.serviceUUID {
                peripheral.discoverCharacteristics(
                    [Self.micTxUUID, Self.spkRxUUID, Self.eventsUUID, Self.hostCmdUUID],
                    for: svc
                )
            } else if svc.uuid == Self.battSvcUUID {
                peripheral.discoverCharacteristics([Self.battLvlUUID], for: svc)
            }
        }
    }

    public func peripheral(
        _ peripheral: CBPeripheral,
        didDiscoverCharacteristicsFor service: CBService,
        error: Error?
    ) {
        guard let chars = service.characteristics else { return }
        for ch in chars {
            switch ch.uuid {
            case Self.micTxUUID, Self.eventsUUID:
                peripheral.setNotifyValue(true, for: ch)
            case Self.spkRxUUID:
                self.spkRxChar = ch
            case Self.hostCmdUUID:
                self.hostCmdChar = ch
            case Self.battLvlUUID:
                peripheral.readValue(for: ch)
                peripheral.setNotifyValue(true, for: ch)
            default:
                break
            }
        }
    }

    public func peripheral(
        _ peripheral: CBPeripheral,
        didUpdateValueFor characteristic: CBCharacteristic,
        error: Error?
    ) {
        guard let data = characteristic.value else { return }

        if characteristic.uuid == Self.micTxUUID {
            guard data.count > 6 else { return }
            let predictor = data.withUnsafeBytes { $0.load(fromByteOffset: 2, as: Int16.self) }
            let stepIndex = data[4]
            var decoder = IMAADPCMState(predictor: Int32(Int16(littleEndian: predictor)), stepIndex: Int(stepIndex))
            let pcm = decoder.decodeBlock(data.subdata(in: 6..<data.count))
            onMicAudioPCM16kHz?(pcm)
            if let dataHandler = onMicAudioData16kHzLE {
                let pcmData = pcm.withUnsafeBufferPointer { Data(buffer: $0) }
                dataHandler(pcmData)
            }
        } else if characteristic.uuid == Self.eventsUUID {
            guard data.count >= 4,
                  let evtType = EventType(rawValue: data[0]),
                  let btn = Button(rawValue: data[1]) else { return }
            let durLE = data.withUnsafeBytes { $0.load(fromByteOffset: 2, as: UInt16.self) }
            let event = ControlEvent(type: evtType, button: btn, durationMs: UInt16(littleEndian: durLE))

            if evtType == .micStreamStarted || evtType == .micStreamStopped {
                DispatchQueue.main.async {
                    self.isStreamingMic = (evtType == .micStreamStarted)
                }
            }
            DispatchQueue.main.async {
                self.onControlEvent?(event)
            }
        } else if characteristic.uuid == Self.battLvlUUID, let pct = data.first {
            DispatchQueue.main.async {
                self.batteryPercent = Int(pct)
            }
        }
    }
}

// MARK: - Bit-Exact Intel/DVI IMA-ADPCM Codec (matches firmware/include/adpcm.h)

private struct IMAADPCMState {
    private static let indexTable: [Int] = [
        -1, -1, -1, -1, 2, 4, 6, 8,
        -1, -1, -1, -1, 2, 4, 6, 8,
    ]
    private static let stepTable: [Int32] = [
        7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
        19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
        50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
        130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
        337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
        876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
        2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
        5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
        15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
    ]

    var predictor: Int32
    var stepIndex: Int

    init(predictor: Int32 = 0, stepIndex: Int = 0) {
        self.predictor = predictor
        self.stepIndex = max(0, min(88, stepIndex))
    }

    mutating func decodeBlock(_ bytes: Data) -> [Int16] {
        var out = [Int16]()
        out.reserveCapacity(bytes.count * 2)
        for byte in bytes {
            out.append(decodeNibble(Int(byte & 0x0F)))
            out.append(decodeNibble(Int((byte >> 4) & 0x0F)))
        }
        return out
    }

    mutating func encodeBlock(_ samples: [Int16]) -> Data {
        var out = Data(count: samples.count / 2)
        for i in stride(from: 0, to: samples.count, by: 2) {
            let lo = encodeSample(samples[i])
            let hi = encodeSample(samples[i + 1])
            out[i >> 1] = (hi << 4) | (lo & 0x0F)
        }
        return out
    }

    private mutating func decodeNibble(_ nibble: Int) -> Int16 {
        let step = Self.stepTable[stepIndex]
        var vpdiff = step >> 3
        if (nibble & 4) != 0 { vpdiff += step }
        if (nibble & 2) != 0 { vpdiff += step >> 1 }
        if (nibble & 1) != 0 { vpdiff += step >> 2 }

        predictor = (nibble & 8) != 0 ? (predictor - vpdiff) : (predictor + vpdiff)
        predictor = max(-32768, min(32767, predictor))
        stepIndex = max(0, min(88, stepIndex + Self.indexTable[nibble & 0x0F]))
        return Int16(predictor)
    }

    private mutating func encodeSample(_ sample: Int16) -> UInt8 {
        var diff = Int32(sample) - predictor
        var nibble: Int = 0
        if diff < 0 {
            nibble = 8
            diff = -diff
        }
        var step = Self.stepTable[stepIndex]
        var vpdiff = step >> 3
        if diff >= step { nibble |= 4; diff -= step; vpdiff += step }
        step >>= 1
        if diff >= step { nibble |= 2; diff -= step; vpdiff += step }
        step >>= 1
        if diff >= step { nibble |= 1; vpdiff += step }

        predictor = (nibble & 8) != 0 ? (predictor - vpdiff) : (predictor + vpdiff)
        predictor = max(-32768, min(32767, predictor))
        stepIndex = max(0, min(88, stepIndex + Self.indexTable[nibble]))
        return UInt8(nibble)
    }
}
