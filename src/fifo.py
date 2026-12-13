import pyrtl as pl

def fifo(depth, width, wr_en, data_in, rd_en, watermark=0, name=''):
    """
    FIFO (First-In-First-Out) Buffer
    
    Parameters:
        depth (int): Anzahl der Einträge im FIFO
        width (int): Bitbreite jedes Eintrags
        wr_en (WireVector): Write Enable Signal
        data_in (WireVector): Eingangsdaten
        rd_en (WireVector): Read Enable Signal
        watermark (int): Schwellwert für Watermark-Signale (default: 0)
        name (str): Prefix für Signal-Namen
    
    Returns:
        tuple: (data_out, control_signals)
            - data_out: Ausgangsdaten
            - control_signals: Dictionary mit 'empty', 'full', 'count', 'below_wm', 'above_wm'
    """
    mem    = pl.MemBlock(bitwidth=width, addrwidth=depth.bit_length(), name=name + '_mem')
    wr_ptr = pl.Register(bitwidth=depth.bit_length(),     name=name + '_wr_ptr')
    rd_ptr = pl.Register(bitwidth=depth.bit_length(),     name=name + '_rd_ptr')
    count  = pl.Register(bitwidth=(depth+1).bit_length(), name=name + '_count')

    with pl.conditional_assignment:
        with wr_en & (count < depth):
            mem[wr_ptr] |= data_in
            wr_ptr.next |= wr_ptr + 1
            count.next  |= count + 1
        with rd_en & (count > 0):
            rd_ptr.next |= rd_ptr + 1
            count.next  |= count - 1

    empty    = count == 0
    full     = count == depth
    data_out = mem[rd_ptr]
    
    # Watermark-Signale (FU740-kompatibel)
    below_wm = count <= watermark  # TX: zu wenig Daten → Warnung
    above_wm = count >= watermark  # RX: zu viele Daten → Warnung

    return data_out, {
        'empty': empty, 
        'full': full, 
        'count': count, 
        'below_wm': below_wm, 
        'above_wm': above_wm
    }