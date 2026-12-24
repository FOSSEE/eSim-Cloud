const { test, expect } = require('../helpers/fixtures')
const { consoleOf, runButton, openSimulator, setCode, expectIdle } = require('../helpers/pages')

const COUNTER = `module tb;
  reg [3:0] n = 0;
  reg clk = 0;
  always #5 clk = ~clk;
  always @(posedge clk) n <= n + 1;
  initial begin
    #101 $display("count=%0d", n);
    $finish;
  end
endmodule
`
const SYSTEM_VERILOG = `module tb;
  typedef enum logic [1:0] {IDLE, BUSY, DONE} state_t;
  state_t state = IDLE;
  logic clk = 0;
  always #5 clk = ~clk;
  always_ff @(posedge clk) if (state != DONE) state <= state_t'(state + 1);
  initial begin
    #51 $display("state=%0d", state);
    $finish;
  end
endmodule
`
const INVERTER = `entity inv is port (a : in bit; y : out bit); end;
architecture rtl of inv is begin y <= not a; end;
`
const INVERTER_TB = `entity inv_tb is end;
architecture sim of inv_tb is
  signal a, y : bit := '0';
begin
  dut : entity work.inv port map (a => a, y => y);
  process begin
    a <= '1'; wait for 5 ns;
    report "y is " & bit'image(y);
    a <= '0'; wait for 5 ns;
    report "y is " & bit'image(y);
    wait;
  end process;
end;
`

const compilerSelect = page => page.locator('select[title="Select Compiler"]')
const tab = (page, name) => page.locator('.verilog-tab').filter({ hasText: name })
const waveform = page => page.locator('.verilog-waveform canvas').first()

/** Leave one tab, the testbench, and put this code in it. */
async function runSingleFile (page, compiler, code) {
  await openSimulator(page, 'hdl')
  await compilerSelect(page).selectOption(compiler)
  await page.locator('.verilog-tab').first().locator('.verilog-tab-close').click()
  await expect(page.locator('.verilog-tab')).toHaveCount(1)
  await setCode(page, code)
  await runButton(page).click()
}

async function uploadVhdl (page, extension) {
  await openSimulator(page, 'hdl')
  await compilerSelect(page).selectOption('vhdl')
  await page.locator('input[type=file]').setInputFiles([
    { name: `inv.${extension}`, mimeType: 'text/plain', buffer: Buffer.from(INVERTER) },
    { name: `inv_tb.${extension}`, mimeType: 'text/plain', buffer: Buffer.from(INVERTER_TB) }
  ])
  await expect(tab(page, `inv_tb.${extension}`)).toBeVisible()
  // Drop the two Verilog example files
  await page.locator('.verilog-tab').first().locator('.verilog-tab-close').click()
  await page.locator('.verilog-tab').first().locator('.verilog-tab-close').click()
  await expect(page.locator('.verilog-tab')).toHaveCount(2)
}

test.describe('HDL simulator', () => {
  test('the example design runs as it is', async ({ page }) => {
    await openSimulator(page, 'hdl')
    await runButton(page).click()
    await expect(consoleOf(page)).toContainText('All tests completed.')
    await expect(consoleOf(page)).toContainText('Waveform data loaded')
    await expectIdle(page)
  })

  test('Icarus Verilog runs with a waveform', async ({ page }) => {
    await runSingleFile(page, 'iverilog', COUNTER)
    await expect(consoleOf(page)).toContainText('count=10')
    await expect(consoleOf(page)).toContainText('Waveform data loaded')
    await expect(waveform(page)).toBeVisible()
    await expectIdle(page)
  })

  test('SystemVerilog runs with a waveform', async ({ page }) => {
    await runSingleFile(page, 'systemverilog', SYSTEM_VERILOG)
    await expect(consoleOf(page)).toContainText('state=2')
    await expect(consoleOf(page)).toContainText('Waveform data loaded')
    await expect(waveform(page)).toBeVisible()
  })

  for (const extension of ['vhd', 'vhdl']) {
    test(`uploaded .${extension} files run with a waveform`, async ({ page }) => {
      await uploadVhdl(page, extension)
      await runButton(page).click()
      await expect(consoleOf(page)).toContainText("y is '0'")
      await expect(consoleOf(page)).toContainText("y is '1'")
      await expect(consoleOf(page)).toContainText('Waveform data loaded')
      await expect(waveform(page)).toBeVisible()
    })
  }

  test('the file picker offers every supported type', async ({ page }) => {
    await openSimulator(page, 'hdl')
    const accepted = (await page.locator('input[type=file]').getAttribute('accept')).split(',')
    expect(accepted).toEqual(expect.arrayContaining(['.v', '.sv', '.vhd', '.vhdl']))
  })

  for (const [compiler, code] of [
    ['iverilog', COUNTER.replace('clk = 0', 'clk = ')],
    ['systemverilog', SYSTEM_VERILOG.replace('typedef enum', 'typedef enumm')],
    ['vhdl', INVERTER_TB.replace('signal a, y : bit', 'signal a, y bit')]
  ]) {
    test(`a ${compiler} syntax error names the line`, async ({ page }) => {
      await runSingleFile(page, compiler, code)
      await expect(consoleOf(page)).toContainText(/failed/)
      const line = compiler === 'systemverilog' ? 2 : 3
      await expect(page.locator('.verilog-console-line')
        .filter({ hasText: new RegExp(`:${line}\\b|line ${line}\\b`) }).first()).toBeVisible()
      await expectIdle(page)
    })
  }
})
