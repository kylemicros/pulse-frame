import { PulseError } from "@/features/pulse/lib/pulse-errors"

const POOL_SIZE = 4
const INIT_A = 0x43b0d7e5
const MULT_A = 0x931e8875
const INIT_B = 0x8b51f9dd
const MULT_B = 0x58f38ded
const MIX_MULT_L = 0xca01f9dd
const MIX_MULT_R = 0x4973f715
const XSHIFT = 16
const WORD = 2 ** 32
const HALF_WORD = 2 ** 16
const MULTIPLIER = 0x2360ed051fc65da44385df649fccf645n
const STATE_BITS = 128
const OUTPUT_BITS = 64
const ROTATION_SHIFT = 122n

function hashmix(value: number, hashConst: { value: number }): number {
  let mixed = (value ^ hashConst.value) >>> 0
  hashConst.value = Math.imul(hashConst.value, MULT_A) >>> 0
  mixed = Math.imul(mixed, hashConst.value) >>> 0
  return (mixed ^ (mixed >>> XSHIFT)) >>> 0
}

function mix(x: number, y: number): number {
  const result = (Math.imul(MIX_MULT_L, x) - Math.imul(MIX_MULT_R, y)) >>> 0
  return (result ^ (result >>> XSHIFT)) >>> 0
}

function entropyWords(seed: number): number[] {
  if (!Number.isSafeInteger(seed) || seed < 0) {
    throw new PulseError(
      "BAD_VALUES",
      `The random seed must be a whole number of zero or more, got ${seed}.`,
      "Pass a whole number seed, as the minute range does.",
    )
  }
  const words: number[] = []
  let rest = seed
  do {
    words.push(rest % WORD)
    rest = Math.floor(rest / WORD)
  } while (rest > 0)
  return words
}

export class SeedSequence {
  readonly pool: Uint32Array

  constructor(seed: number) {
    const entropy = entropyWords(seed)
    const pool = new Uint32Array(POOL_SIZE)
    const hashConst = { value: INIT_A }
    for (let index = 0; index < POOL_SIZE; index += 1) {
      pool[index] = hashmix(index < entropy.length ? entropy[index] : 0, hashConst)
    }
    for (let source = 0; source < POOL_SIZE; source += 1) {
      for (let target = 0; target < POOL_SIZE; target += 1) {
        if (source !== target) {
          pool[target] = mix(pool[target], hashmix(pool[source], hashConst))
        }
      }
    }
    for (let source = POOL_SIZE; source < entropy.length; source += 1) {
      for (let target = 0; target < POOL_SIZE; target += 1) {
        pool[target] = mix(pool[target], hashmix(entropy[source], hashConst))
      }
    }
    this.pool = pool
  }

  generateState32(count: number): Uint32Array {
    const state = new Uint32Array(count)
    let hashConst = INIT_B
    for (let index = 0; index < count; index += 1) {
      let value = (this.pool[index % POOL_SIZE] ^ hashConst) >>> 0
      hashConst = Math.imul(hashConst, MULT_B) >>> 0
      value = Math.imul(value, hashConst) >>> 0
      state[index] = (value ^ (value >>> XSHIFT)) >>> 0
    }
    return state
  }

  generateState64(count: number): bigint[] {
    const words = this.generateState32(2 * count)
    return Array.from({ length: count }, (_, index) => (BigInt(words[2 * index + 1]) << 32n) | BigInt(words[2 * index]))
  }
}

function stepped(state: bigint, increment: bigint): bigint {
  return BigInt.asUintN(STATE_BITS, state * MULTIPLIER + increment)
}

export class Pcg64 {
  private current: bigint
  private readonly addend: bigint
  private spare = 0
  private hasSpare = false

  constructor(seed: number) {
    const [stateHigh, stateLow, incrementHigh, incrementLow] = new SeedSequence(seed).generateState64(4)
    const initState = (stateHigh << 64n) | stateLow
    const initSequence = (incrementHigh << 64n) | incrementLow
    this.addend = BigInt.asUintN(STATE_BITS, (initSequence << 1n) | 1n)
    const started = stepped(0n, this.addend)
    this.current = stepped(BigInt.asUintN(STATE_BITS, started + initState), this.addend)
  }

  get state(): bigint {
    return this.current
  }

  get increment(): bigint {
    return this.addend
  }

  nextUint64(): bigint {
    this.current = stepped(this.current, this.addend)
    const folded = BigInt.asUintN(OUTPUT_BITS, (this.current >> 64n) ^ this.current)
    const turn = this.current >> ROTATION_SHIFT
    return BigInt.asUintN(OUTPUT_BITS, (folded >> turn) | (folded << (64n - turn)))
  }

  nextUint32(): number {
    if (this.hasSpare) {
      this.hasSpare = false
      return this.spare
    }
    const word = this.nextUint64()
    this.spare = Number(word >> 32n)
    this.hasSpare = true
    return Number(BigInt.asUintN(32, word))
  }
}

function highWordOfProduct(value: number, factor: number): number {
  const upper = Math.floor(value / HALF_WORD)
  const lower = value % HALF_WORD
  return Math.floor((upper * factor + Math.floor((lower * factor) / HALF_WORD)) / HALF_WORD)
}

class WordStream {
  private readonly source: Pcg64
  private words = new Uint32Array(1024)
  private filled = 0

  constructor(seed: number) {
    this.source = new Pcg64(seed)
  }

  wordAt(index: number): number {
    while (index >= this.filled) {
      if (this.filled === this.words.length) {
        const grown = new Uint32Array(this.words.length * 2)
        grown.set(this.words)
        this.words = grown
      }
      this.words[this.filled] = this.source.nextUint32()
      this.filled += 1
    }
    return this.words[index]
  }
}

const streams = new Map<number, WordStream>()

function streamFor(seed: number): WordStream {
  const known = streams.get(seed)
  if (known !== undefined) {
    return known
  }
  const made = new WordStream(seed)
  streams.set(seed, made)
  return made
}

export class Generator {
  private readonly stream: WordStream
  private cursor = 0

  constructor(seed: number) {
    this.stream = streamFor(seed)
  }

  private nextUint32(): number {
    const word = this.stream.wordAt(this.cursor)
    this.cursor += 1
    return word
  }

  private boundedLemire(range: number): number {
    const exclusive = range + 1
    let value = this.nextUint32()
    let leftover = Math.imul(value, exclusive) >>> 0
    if (leftover < exclusive) {
      const threshold = (WORD - exclusive) % exclusive
      while (leftover < threshold) {
        value = this.nextUint32()
        leftover = Math.imul(value, exclusive) >>> 0
      }
    }
    return highWordOfProduct(value, exclusive)
  }

  integers(low: number, high: number, count: number): Float64Array {
    const range = high - 1 - low
    if (!Number.isSafeInteger(low) || !Number.isSafeInteger(high) || range < 0 || range > WORD - 1) {
      throw new PulseError(
        "BAD_VALUES",
        `The draw range ${low} to ${high} must be whole numbers with low below high and at most 2^32 values apart.`,
        "Pass a low and an exclusive high like the minute range does.",
      )
    }
    const draws = new Float64Array(count)
    for (let index = 0; index < count; index += 1) {
      draws[index] = low + this.bounded(range)
    }
    return draws
  }

  private bounded(range: number): number {
    if (range === 0) {
      return 0
    }
    if (range === WORD - 1) {
      return this.nextUint32()
    }
    return this.boundedLemire(range)
  }
}

export function defaultRng(seed: number): Generator {
  return new Generator(seed)
}
