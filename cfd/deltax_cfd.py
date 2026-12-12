"""DeltaX-CFD: D2Q9 BGK solver, horizontal idealized flow.
Synthetic verification only; not a calibrated San Carlos Dos simulation.
Dependencies: numpy. Run: python deltax_cfd.py
"""
import numpy as np
import json

C = np.array([[0,0],[1,0],[0,1],[-1,0],[0,-1],[1,1],[-1,1],[-1,-1],[1,-1]])
W = np.array([4/9,1/9,1/9,1/9,1/9,1/36,1/36,1/36,1/36])
OPP = [0,3,4,1,2,7,8,5,6]

def equilibrium(rho, ux, uy):
    cu = C[:,0,None,None]*ux + C[:,1,None,None]*uy
    return W[:,None,None]*rho*(1+3*cu+4.5*cu**2-1.5*(ux**2+uy**2))

def macro(f):
    rho = f.sum(axis=0)
    ux = (f[1]+f[5]+f[8]-f[3]-f[6]-f[7])/rho
    uy = (f[2]+f[5]+f[6]-f[4]-f[7]-f[8])/rho
    return rho,ux,uy

def simulate(solid, steps=2400, u0=0.04, tau=0.56):
    """Eastward lattice inflow, open approximate outlet, periodic north/south.
    No terrain or canopy drag yet; solid mask denotes impermeable obstacles.
    Lattice units only; dx/dt scaling and local validation required for SI.
    """
    solid = np.asarray(solid,dtype=bool)
    if solid.ndim != 2 or min(solid.shape)<8 or solid[:,[0,-1]].any():
        raise ValueError('2D mask with clear inlet and outlet required')
    if not (0<u0<=0.08 and 0.5<tau<2 and steps>0):
        raise ValueError('Invalid low-Mach numerical parameters')
    rho=np.ones(solid.shape); ux=np.full(solid.shape,u0); uy=np.zeros(solid.shape)
    ux[solid]=0
    f=equilibrium(rho,ux,uy)
    for k in range(steps):
        rho,ux,uy=macro(f)
        ux[solid]=uy[solid]=0
        post=f+(equilibrium(rho,ux,uy)-f)/tau
        # Link-wise halfway bounce-back, from fluid cells facing solids.
        for i,(cx,cy) in enumerate(C):
            f[i]=np.roll(post[i],(cy,cx),axis=(0,1))
            blocked=np.roll(solid,(cy,cx),axis=(0,1)) & ~solid
            f[i,blocked]=post[OPP[i],blocked]
        # Zou-He velocity inlet; copy only incoming populations at outlet.
        a=f[:,:,0]
        r=(a[0]+a[2]+a[4]+2*(a[3]+a[6]+a[7]))/(1-u0)
        a[1]=a[3]+2*r*u0/3
        a[5]=a[7]+(a[4]-a[2])/2+r*u0/6
        a[8]=a[6]+(a[2]-a[4])/2+r*u0/6
        f[[3,6,7],:,-1]=f[[3,6,7],:,-2]
        if k%100==0 and (not np.isfinite(f).all() or np.min(f)<0):
            raise RuntimeError(f'Unstable distribution at step {k}')
    rho,ux,uy=macro(f)
    ux[solid]=uy[solid]=0
    if not np.isfinite(f).all() or np.min(f)<0:
        raise RuntimeError('Unstable final distribution')
    return rho,ux,uy

def diagnostics(rho,ux,uy,solid,u0):
    fluid=~solid
    speed=np.hypot(ux,uy)
    inlet=float(np.sum(rho[:,0]*ux[:,0])); outlet=float(np.sum(rho[:,-1]*ux[:,-1]))
    return dict(inlet_flux=inlet,outlet_flux=outlet,
                flux_mismatch_pct=100*abs(outlet-inlet)/abs(inlet),
                max_mach=float(speed[fluid].max()*np.sqrt(3)),
                max_solid_speed=float(speed[solid].max()) if solid.any() else 0.,
                max_density_deviation_pct=float(100*np.max(np.abs(rho[fluid]-1))),
                inlet_velocity_error=float(np.max(np.abs(ux[:,0]-u0))))

def self_test():
    y,x=np.indices((64,144)); u0=.04; tau=.56
    clear=np.zeros_like(x,dtype=bool)
    rho,ux,uy=simulate(clear,steps=200,u0=u0,tau=tau)
    uniform=float(np.max(np.abs(ux-u0))+np.max(np.abs(uy)))
    assert uniform<1e-10,uniform
    solid=(x-36)**2+(y-32)**2<=8**2
    rho,ux,uy=simulate(solid,steps=2400,u0=u0,tau=tau)
    d=diagnostics(rho,ux,uy,solid,u0)
    d.update(uniform_flow_error=uniform,reynolds_nominal=u0*16/((tau-.5)/3),
             wake_center_speed=float(ux[32,52]), upstream_speed=float(ux[32,15]),
             grid=list(solid.shape),steps=2400)
    assert d['max_mach']<.3 and d['inlet_velocity_error']<1e-10
    assert d['flux_mismatch_pct']<5 and d['max_solid_speed']==0
    assert d['wake_center_speed']<d['upstream_speed']
    np.savez_compressed('deltax_cfd_synthetic.npz',rho=rho,ux=ux,uy=uy,solid=solid)
    print(json.dumps(d,indent=2))
    return d

if __name__=='__main__':
    self_test()
