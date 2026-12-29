import { ContainerKeeper } from "./container-keeper.ts";
import type { DrawingTask } from "./drawing-task.ts";

/** Only this container knows the name, and it leads only to its own `DrawingGateway`. */
const GATEWAY_HOST = "satr.internal";

/** Keeps the container that draws the pages of one PDF (backend/page_drawer). It has no keys
 *  and no internet: all it reaches is its gateway. */
export class DrawingContainer extends ContainerKeeper<DrawingTask> {
  protected readonly kind = "drawings";

  protected async describeContainer(drawing: DrawingTask): Promise<ContainerStartupOptions> {
    // Lasts until the container stops, so each new one needs it again.
    await this.container.interceptOutboundHttp(GATEWAY_HOST, this.ctx.exports.DrawingGateway({ props: drawing }));
    return {
      image: this.container.images.pageDrawer,
      // Drawing keeps one processor busy. The PDF is on the disk, a few pages are in memory.
      instance: { vcpu: 1, memoryMib: 2048, diskMb: 4000 },
      enableInternet: false,
      env: {
        PDF_URL: `http://${GATEWAY_HOST}/mushaf.pdf`,
        PDF_SHA256: drawing.pdfSha256,
        PAGE_IMAGES_URL: `http://${GATEWAY_HOST}/pages`,
        REPORT_URL: `http://${GATEWAY_HOST}/report`,
      },
    };
  }
}
