import test from "node:test";
import assert from "node:assert/strict";
import {evaluate, parseTable, samples} from "./compare.ts";
const check=(source,claim)=>evaluate(parseTable(source),parseTable(claim)[0]).status
test("same value in incompatible conditions",()=>{
 const s=samples[0]
 assert.deepEqual(parseTable(s.claims).map(r=>evaluate(parseTable(s.source),r).status),["冲突","一致","冲突","待核实"])
})
test("independent models and omitted data",()=>{
 assert.equal(check("A Pro|时间|开|5 h","A|时间|开|5 h"),"待核实")
 assert.equal(check("A|时间|关|5 h","A|时间|开|5 h"),"待核实")
})
test("duplicate sources are not resolved arbitrarily",()=>{
 assert.equal(check("A|容量|冷|500 mL\nA|容量|冷|480 mL","A|容量|冷|480 mL"),"待核实")
})
test("unit aliases, exact scale, uncertain units",()=>{
 assert.equal(check("A|重量|标准|0.32 kg","A\t重量\t标准\t320 克"),"一致")
 assert.equal(check("A|重量|标准|1.2 kg","A|重量|标准|1.2 W"),"待核实")
 assert.equal(check("A|重量|标准|5 g","A|重量|标准|5.1 g"),"冲突")
})
test("validation",()=>{
 for (const bad of ["A|B|C","A||C|D","",Array(101).fill("A|B|C|D").join("\n")])assert.throws(()=>parseTable(bad))
})
