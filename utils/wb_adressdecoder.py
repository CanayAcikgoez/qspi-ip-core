"""
Wishbone Address Decoder mit Address Translation
Für Multi-SPI System
"""
import pyrtl as pl
from collections import OrderedDict


def wishbone_decoder(wb_addr_global, wb_data_i, wb_we, wb_stb, device_map):
    """
    Wishbone Address Decoder mit Address Translation
    
    Args:
        wb_addr_global: Globale Wishbone-Adresse (32-bit)
        wb_data_i: Wishbone Write-Daten (32-bit)
        wb_we: Wishbone Write-Enable
        wb_stb: Wishbone Strobe (global)
        device_map: OrderedDict mit {'name': base_address}
                    MUSS absteigend sortiert sein!
    
    Returns:
        Dictionary mit:
        - 'device_name_stb': Strobe für Device
        - 'device_name_addr': Lokale Adresse für Device
        - 'device_name_sel': Select-Signal (kombinatorisch)
        
    Usage:
        device_map = OrderedDict([
            ('spi1', 0x0100),
            ('spi0', 0x0000),
        ])
        
        dec = wishbone_decoder(wb_addr, wb_data_i, wb_we, wb_stb, device_map)
        
        # Dann an SPI anschließen:
        io_out_0, ... = spi_master_core(
            wb_addr=dec['spi0_addr'],
            wb_stb=dec['spi0_stb'],
            ...
        )
    """
    
    outputs = {}
    device_list = list(device_map.items())
    
    # Für jedes Device berechnen wir den Range
    for i, (name, base_addr) in enumerate(device_list):
        base_const = pl.Const(base_addr, bitwidth=wb_addr_global.bitwidth)
        
        # Obere Grenze: Nächstes Device oder 0xFFFFFFFF
        if i > 0:  # Es gibt ein Device mit höherer Adresse
            next_base = device_list[i-1][1]
            upper_const = pl.Const(next_base, bitwidth=wb_addr_global.bitwidth)
            # Match wenn: base_addr <= addr < next_base
            match = (wb_addr_global >= base_const) & (wb_addr_global < upper_const)
        else:  # Höchstes Device (nur untere Grenze)
            match = (wb_addr_global >= base_const)
        
        # Select-Signal (kombinatorisch, für Multiplexer)
        sel = pl.WireVector(1, name=f'{name}_sel')
        sel <<= match
        outputs[f'{name}_sel'] = sel
        
        # Strobe für dieses Device (nur aktiv wenn selected UND global_stb)
        stb = pl.WireVector(1, name=f'{name}_stb')
        stb <<= match & wb_stb
        outputs[f'{name}_stb'] = stb
        
        # ==================== Address Translation ====================
        # Lokale Adresse = Global - Base
        local_addr = pl.WireVector(32, name=f'{name}_addr')
        local_addr <<= wb_addr_global - base_const
        outputs[f'{name}_addr'] = local_addr
    
    return outputs


def wishbone_mux(device_outputs, device_map):
    """
    Multiplexer für Wishbone-Rückweg (data_o, ack)
    
    Args:
        device_outputs: Dict mit {'device_name': {'data_o': wire, 'ack': wire}}
        device_map: OrderedDict mit Device-Namen (gleiche Reihenfolge wie decoder)
    
    Returns:
        (wb_data_o, wb_ack): Gemultiplexte Signale
    """
    
    # Sammle alle Select-Signale (vom Decoder)
    device_names = list(device_map.keys())
    
    # Data Multiplexer
    wb_data_o = pl.WireVector(32, 'wb_data_o_muxed')
    wb_ack = pl.WireVector(1, 'wb_ack_muxed')
    
    # Erste Device als Fallback
    first_device = device_names[0]
    data_result = device_outputs[first_device]['data_o']
    ack_result = device_outputs[first_device]['ack']
    
    # Durch alle Devices iterieren (rückwärts, damit priority stimmt)
    for name in reversed(device_names[1:]):
        sel = device_outputs[name]['sel']
        data_result = pl.select(sel, 
                                truecase=device_outputs[name]['data_o'],
                                falsecase=data_result)
        ack_result = pl.select(sel,
                              truecase=device_outputs[name]['ack'],
                              falsecase=ack_result)
    
    wb_data_o <<= data_result
    wb_ack <<= ack_result
    
    return wb_data_o, wb_ack


# ==================== Test ====================
if __name__ == "__main__":
    pl.reset_working_block()
    
    # Inputs
    wb_addr = pl.Input(32, 'wb_addr')
    wb_data_i = pl.Input(32, 'wb_data_i')
    wb_we = pl.Input(1, 'wb_we')
    wb_stb = pl.Input(1, 'wb_stb')
    
    # Device Map (MUSS absteigend sortiert sein!)
    device_map = OrderedDict([
        ('spi1', 0x0100),
        ('spi0', 0x0000),
    ])
    
    # Decoder
    dec = wishbone_decoder(wb_addr, wb_data_i, wb_we, wb_stb, device_map)
    
    # Debug Outputs
    for key, wire in dec.items():
        out = pl.Output(wire.bitwidth, name=f'out_{key}')
        out <<= wire
    
    # Simulation
    trace = pl.SimulationTrace()
    sim = pl.Simulation(tracer=trace)
    
    def step(**kwargs):
        d = {'wb_addr': 0, 'wb_data_i': 0, 'wb_we': 0, 'wb_stb': 0}
        d.update(kwargs)
        sim.step(d)
    
    print("=== Wishbone Decoder Test ===\n")
    
    # Test 1: SPI0 Adresse (0x0048 → txdata)
    print("Test 1: Access SPI0 @ 0x0048 (txdata)")
    step(wb_addr=0x0048, wb_data_i=0xAB, wb_we=1, wb_stb=1)
    print(f"  spi0_sel: {sim.inspect('out_spi0_sel')}")
    print(f"  spi0_stb: {sim.inspect('out_spi0_stb')}")
    print(f"  spi0_addr: 0x{sim.inspect('out_spi0_addr'):04X} (should be 0x0048)")
    print(f"  spi1_sel: {sim.inspect('out_spi1_sel')}")
    print(f"  spi1_stb: {sim.inspect('out_spi1_stb')}")
    print()
    
    # Test 2: SPI1 Adresse (0x0148 → txdata)
    print("Test 2: Access SPI1 @ 0x0148 (txdata)")
    step(wb_addr=0x0148, wb_data_i=0xCD, wb_we=1, wb_stb=1)
    print(f"  spi0_sel: {sim.inspect('out_spi0_sel')}")
    print(f"  spi0_stb: {sim.inspect('out_spi0_stb')}")
    print(f"  spi1_sel: {sim.inspect('out_spi1_sel')}")
    print(f"  spi1_stb: {sim.inspect('out_spi1_stb')}")
    print(f"  spi1_addr: 0x{sim.inspect('out_spi1_addr'):04X} (should be 0x0048)")
    print()
    
    # Test 3: Kein Strobe (stb=0)
    print("Test 3: stb=0 (no access)")
    step(wb_addr=0x0048, wb_stb=0)
    print(f"  spi0_stb: {sim.inspect('out_spi0_stb')} (should be 0)")
    print(f"  spi1_stb: {sim.inspect('out_spi1_stb')} (should be 0)")
    print()
    
    # Test 4: Grenzfall - Exakt Base-Adresse
    print("Test 4: Access SPI0 @ 0x0000 (sckdiv)")
    step(wb_addr=0x0000, wb_stb=1)
    print(f"  spi0_sel: {sim.inspect('out_spi0_sel')}")
    print(f"  spi0_addr: 0x{sim.inspect('out_spi0_addr'):04X} (should be 0x0000)")
    print()
    
    print("Test 5: Access SPI1 @ 0x0100 (sckdiv)")
    step(wb_addr=0x0100, wb_stb=1)
    print(f"  spi1_sel: {sim.inspect('out_spi1_sel')}")
    print(f"  spi1_addr: 0x{sim.inspect('out_spi1_addr'):04X} (should be 0x0000)")
    print()
    
    print("✅ Decoder Test abgeschlossen!")